"""Remote AF3/Slurm orchestration using existing SSH transports.

No institutional commands, paths or scheduler profiles.
No inference is executed on the login node.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import posixpath
import re
import shlex
import subprocess
import tarfile
import tempfile
import time

from .transport import SSHTransport, RemoteConnectionError
from .openssh import OpenSSHTransport
from .profiles import safe_relative_path

from ppigfinder.hpc.slurm import SlurmAdapter


# Bundles with at least this many files travel as one archive.
ARCHIVE_UPLOAD_MIN_FILES = 200


def execute_remote(
    transport,
    argv,
    *,
    timeout=60,
):
    """Run one argv through an existing authenticated SSH transport."""

    argv = list(argv)

    if not argv or any(
        not isinstance(x, str)
        or chr(0) in x
        for x in argv
    ):
        raise ValueError("Invalid remote command")

    transport._sftp_required()

    command = shlex.join([
        "env",
        "LC_ALL=C",
        *argv,
    ])

    if isinstance(transport, OpenSSHTransport):

        full_argv = (
            transport._base_argv()
            + [
                "-o", "BatchMode=yes",
                "-o", "ControlMaster=no",
                "-T",
            ]
            + transport._target_args()
            + [command]
        )

        return subprocess.run(
            full_argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            check=False,
        )

    if not isinstance(transport, SSHTransport):
        raise TypeError("Unsupported SSH transport")

    if transport._client is None:
        raise RemoteConnectionError("Not connected")

    connection = transport._client.get_transport()

    if connection is None or not connection.is_active():
        raise RemoteConnectionError("SSH connection unavailable")

    channel = connection.open_session(timeout=timeout)

    stdout = bytearray()
    stderr = bytearray()

    deadline = time.monotonic() + timeout
    maximum = 32 * 1024 * 1024

    try:
        channel.settimeout(timeout)
        channel.exec_command(command)

        while True:

            if channel.recv_ready():
                stdout.extend(channel.recv(65536))

            if channel.recv_stderr_ready():
                stderr.extend(channel.recv_stderr(65536))

            if len(stdout) + len(stderr) > maximum:
                raise RemoteConnectionError(
                    "Remote command output exceeds limit"
                )

            if (
                channel.exit_status_ready()
                and not channel.recv_ready()
                and not channel.recv_stderr_ready()
            ):
                return subprocess.CompletedProcess(
                    argv,
                    channel.recv_exit_status(),
                    stdout.decode("utf-8", errors="replace"),
                    stderr.decode("utf-8", errors="replace"),
                )

            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(argv, timeout)

            time.sleep(0.02)

    finally:
        channel.close()


@dataclass(frozen=True)
class RemoteBundleReceipt:

    remote_root: str
    checksum_sha256: str
    files_uploaded: int
    job_count: int
    task_count: int


def _sha256(path: Path) -> str:

    digest = hashlib.sha256()

    with path.open("rb") as stream:
        for chunk in iter(
            lambda: stream.read(1024 * 1024),
            b"",
        ):
            digest.update(chunk)

    return digest.hexdigest()


def _read_bundle(root: Path):

    if not root.is_dir() or root.is_symlink():
        raise ValueError("Invalid bundle directory")

    checksums = root / "SHA256SUMS"

    if not checksums.is_file() or checksums.is_symlink():
        raise ValueError("Missing bundle checksums")

    records = {}

    for line in checksums.read_text(
        encoding="utf-8"
    ).splitlines():

        match = re.fullmatch(
            r"([a-f0-9]{64})  (.+)",
            line,
        )

        if not match:
            raise ValueError("Invalid checksum record")

        digest, relative = match.groups()

        safe_relative_path(relative)

        if relative in records:
            raise ValueError("Duplicate checksum record")

        path = root / relative

        if not path.is_file() or path.is_symlink():
            raise ValueError(
                f"Invalid bundle file: {relative}"
            )

        if _sha256(path) != digest:
            raise ValueError(
                f"Checksum mismatch: {relative}"
            )

        records[relative] = digest

    actual = set()

    for path in root.rglob("*"):

        if path.is_symlink():
            raise ValueError("Bundle contains a symlink")

        if path.is_file():
            actual.add(
                path.relative_to(root).as_posix()
            )

    if actual != set(records) | {"SHA256SUMS"}:
        raise ValueError("Untracked or missing bundle files")

    required = {
        "manifest.json",
        "run_array.sh",
        "submit.sh",
    }

    if not required.issubset(records):
        raise ValueError("Incomplete AF3 bundle")

    manifest = json.loads(
        (root / "manifest.json").read_text(
            encoding="utf-8"
        )
    )

    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported bundle schema")

    for field in ("job_count", "task_count"):

        value = manifest.get(field)

        if type(value) is not int or value < 1:
            raise ValueError(
                f"Invalid manifest field: {field}"
            )

    return manifest, sorted(actual)


class RemoteAF3Slurm:

    # A local workspace copies files directly; only SSH links use archives.
    archive_uploads = True

    def __init__(
        self,
        transport,
        *,
        run=None,
    ):

        self.transport = transport

        self._run = run or (
            lambda argv, timeout:
            execute_remote(
                transport,
                argv,
                timeout=timeout,
            )
        )

    def _checked(
        self,
        argv,
        *,
        timeout=60,
    ):

        result = self._run(
            argv,
            timeout=timeout,
        )

        if result.returncode != 0:
            raise RemoteConnectionError(
                result.stderr.strip()
                or result.stdout.strip()
                or f"Remote exit code {result.returncode}"
            )

        return result.stdout

    def resources(self):

        def remote_run(argv, **kwargs):
            return self._run(
                argv,
                timeout=kwargs.get("timeout", 30),
            )

        return SlurmAdapter(
            run=remote_run
        ).resources()

    def bundle_path(self, name: str):

        safe_relative_path(name)

        if "/" in name:
            raise ValueError(
                "Expected one experiment directory name"
            )

        return posixpath.join(
            self.transport.remote_root,
            name,
        )

    def upload_bundle(
        self,
        local_root,
        name,
    ):

        root = Path(local_root).absolute()

        manifest, files = _read_bundle(root)

        remote = self.bundle_path(name)

        if manifest.get("remote_root") != remote:
            raise ValueError(
                "Bundle was generated for a different remote path"
            )

        sftp = self.transport._sftp_required()

        self.transport._ensure_folder(
            self.transport.remote_root
        )

        # Exclusive creation: never overwrite an experiment.
        sftp.mkdir(remote, mode=0o700)

        try:

            directories = {
                "inputs",
                "tasks",
                "results",
                "logs",
            }

            for relative in files:

                parent = Path(relative).parent

                for part in parent.parents:
                    if part.as_posix() != ".":
                        directories.add(part.as_posix())

                if parent.as_posix() != ".":
                    directories.add(parent.as_posix())

            for relative in sorted(
                directories,
                key=lambda x: (x.count("/"), x),
            ):
                self.transport._ensure_folder(
                    posixpath.join(remote, relative)
                )

            if (
                self.archive_uploads
                and len(files) >= ARCHIVE_UPLOAD_MIN_FILES
            ):
                # Thousands of small files over SFTP are slow and keep the
                # link busy for a long time. Send one archive and unpack it
                # inside the new experiment folder; verify() below still
                # checks every file against SHA256SUMS.
                self._upload_as_archive(sftp, root, remote, files)
            else:
                for relative in files:

                    sftp.put(
                        str(root / relative),
                        posixpath.join(remote, relative),
                        confirm=True,
                    )

            receipt = RemoteBundleReceipt(
                remote_root=remote,
                checksum_sha256=_sha256(
                    root / "SHA256SUMS"
                ),
                files_uploaded=len(files),
                job_count=manifest["job_count"],
                task_count=manifest["task_count"],
            )

            self.verify(receipt)

            return receipt

        except Exception as exc:

            # Preserve incomplete uploads for diagnosis.
            # Never recursively delete remote files.
            raise RemoteConnectionError(
                f"Bundle upload incomplete at {remote}. "
                "Inspect it before retrying."
            ) from exc

    def _upload_as_archive(self, sftp, root, remote, files):

        archive_name = ".ppigfinder_bundle_upload.tar.gz"
        remote_archive = posixpath.join(remote, archive_name)

        with tempfile.TemporaryDirectory(
            prefix="ppig-archive-"
        ) as scratch:

            local_archive = Path(scratch) / archive_name

            with tarfile.open(local_archive, "w:gz") as tar:

                for relative in files:
                    tar.add(
                        root / relative,
                        arcname=relative,
                        recursive=False,
                    )

            sftp.put(
                str(local_archive),
                remote_archive,
                confirm=True,
            )

        self._checked(
            [
                "tar",
                "-xzf",
                remote_archive,
                "-C",
                remote,
                "--no-same-owner",
            ],
            timeout=1800,
        )

        # Only the single archive created above is removed.
        sftp.remove(remote_archive)

    def verify(self, receipt):

        root = receipt.remote_root

        if root != self.bundle_path(
            posixpath.basename(root)
        ):
            raise ValueError(
                "Bundle is outside the remote workspace"
            )

        output = self._checked([
            "sha256sum",
            "--",
            posixpath.join(root, "SHA256SUMS"),
        ])

        if output.split()[0] != receipt.checksum_sha256:
            raise RemoteConnectionError(
                "Remote checksum manifest differs"
            )

        self._checked(
            [
                "bash",
                "-c",
                'cd -- "$1" && sha256sum --quiet -c SHA256SUMS',
                "ppig-verify",
                root,
            ],
            timeout=300,
        )

        return True

    def validate(self, receipt):

        self.verify(receipt)

        return self._checked(
            [
                "bash",
                posixpath.join(
                    receipt.remote_root,
                    "submit.sh",
                ),
                "--validate",
            ],
            timeout=300,
        )

    def submit(
        self,
        receipt,
        *,
        confirm=False,
    ):

        if confirm is not True:
            raise ValueError(
                "Explicit submission confirmation required"
            )

        self.validate(receipt)

        sftp = self.transport._sftp_required()

        marker = posixpath.join(
            receipt.remote_root,
            ".submission_attempt",
        )

        # Atomic lock. If sbatch times out, do not submit twice.
        try:
            sftp.mkdir(marker, mode=0o700)

        except OSError as exc:
            raise RemoteConnectionError(
                "Cannot acquire submission lock. "
                "Check the existing job history before retrying."
            ) from exc

        try:

            output = self._checked(
                [
                    "bash",
                    posixpath.join(
                        receipt.remote_root,
                        "submit.sh",
                    ),
                    "--submit",
                ],
                timeout=300,
            )

            lines = [
                line.strip()
                for line in output.splitlines()
                if line.strip()
            ]

            match = re.fullmatch(
                r"([1-9][0-9]*)(?:;[^\s;]+)?",
                lines[-1] if lines else "",
            )

            if not match:
                raise RemoteConnectionError(
                    "Could not confirm Slurm job ID"
                )

            job_id = match.group(1)

            with sftp.open(
                posixpath.join(marker, "job_id.txt"),
                "w",
            ) as stream:
                stream.write(job_id + "\n")

            return job_id

        except Exception as exc:
            raise RemoteConnectionError(
                "Submission result uncertain or failed. "
                "Do not automatically retry. Check the Slurm queue."
            ) from exc

    @staticmethod
    def _job_id(value):

        if not isinstance(value, str) or not re.fullmatch(
            r"[1-9][0-9]*",
            value,
        ):
            raise ValueError(
                "Expected a numeric Slurm job ID"
            )

        return value

    def array_status(self, job_id):

        job_id = self._job_id(job_id)

        queue = self._run(
            [
                "squeue",
                "--array",
                "--noheader",
                f"--jobs={job_id}",
                "--format=%i|%T|%R",
            ],
            timeout=30,
        )

        if queue.returncode != 0 and (
            "invalid job id" not in queue.stderr.lower()
        ):
            raise RemoteConnectionError(
                queue.stderr.strip()
                or "squeue failed"
            )

        queued = []

        if queue.returncode == 0:

            for line in queue.stdout.splitlines():

                if not line.strip():
                    continue

                jid, state, reason = line.split("|", 2)

                queued.append({
                    "job_id": jid.strip(),
                    "state": state.strip(),
                    "reason": reason.strip(),
                })

        accounting = self._run(
            [
                "sacct",
                "--allocations",
                "--noheader",
                "--parsable2",
                f"--jobs={job_id}",
                "--format=JobID,State%40,ExitCode,Elapsed",
            ],
            timeout=30,
        )

        accounted = []

        if accounting.returncode == 0:

            for line in accounting.stdout.splitlines():

                if not line.strip():
                    continue

                jid, state, code, *rest = line.split("|")

                accounted.append({
                    "job_id": jid.strip(),
                    "state": state.strip(),
                    "exit_code": code.strip(),
                    "elapsed": rest[0].strip() if rest else "",
                })

        return {
            "job_id": job_id,
            "queue": queued,
            "accounting": accounted,
            "accounting_available": (
                accounting.returncode == 0
            ),
            "accounting_error": (
                accounting.stderr.strip()
                if accounting.returncode else ""
            ),
        }

    def cancel(self, job_id, *, confirm=False):

        if confirm is not True:
            raise ValueError(
                "Explicit cancellation confirmation required"
            )

        self._checked([
            "scancel",
            self._job_id(job_id),
        ])


    def recover_bundle(self, local_root):
        """Reattach a local bundle to its verified remote experiment."""

        root = Path(local_root).absolute()
        manifest, files = _read_bundle(root)

        remote = manifest["remote_root"]
        name = posixpath.basename(remote)

        if remote != self.bundle_path(name):
            raise ValueError(
                "Experiment belongs to a different remote workspace"
            )

        receipt = RemoteBundleReceipt(
            remote_root=remote,
            checksum_sha256=_sha256(root / "SHA256SUMS"),
            files_uploaded=len(files),
            job_count=manifest["job_count"],
            task_count=manifest["task_count"],
        )

        self.verify(receipt)

        sftp = self.transport._sftp_required()

        marker = posixpath.join(
            remote, ".submission_attempt"
        )

        import stat

        attempted = False
        job_id = None

        try:
            attrs = sftp.lstat(marker)

        except OSError as exc:
            if getattr(exc, "errno", None) != 2:
                raise

        else:
            if not stat.S_ISDIR(attrs.st_mode):
                raise ValueError("Invalid submission marker")

            attempted = True

            marker_file = posixpath.join(
                marker, "job_id.txt"
            )

            try:
                attrs = sftp.lstat(marker_file)

            except OSError as exc:
                if getattr(exc, "errno", None) != 2:
                    raise

            else:
                if not stat.S_ISREG(attrs.st_mode):
                    raise ValueError("Invalid job ID file")

                with sftp.open(marker_file, "r") as stream:
                    value = stream.read(256)

                if isinstance(value, bytes):
                    value = value.decode("utf-8")

                job_id = self._job_id(value.strip())

        return receipt, job_id, attempted

    def download_results(self, receipt, destination):
        """Download results and logs into a new local directory.

        Verify the bundle identity first, reject symlinks and
        use checksum-verified SFTP downloads. Never overwrite
        an existing local result directory.
        """

        import os
        import shutil
        import stat
        import tempfile

        self.verify(receipt)

        target = Path(destination).expanduser().absolute()

        if target.exists() or target.is_symlink():
            raise FileExistsError(target)

        remote = receipt.remote_root
        experiment = posixpath.basename(remote)

        if remote != self.bundle_path(experiment):
            raise ValueError("Invalid remote experiment path")

        sftp = self.transport._sftp_required()

        target.parent.mkdir(parents=True, exist_ok=True)

        stage = Path(tempfile.mkdtemp(
            prefix=".af3-download-",
            dir=target.parent,
        ))

        downloaded = []

        def check_directory(path):
            attrs = sftp.lstat(path)

            if not stat.S_ISDIR(attrs.st_mode):
                raise ValueError(
                    f"Not a real remote directory: {path}"
                )

        def visit(relative):

            full = posixpath.join(remote, relative)

            check_directory(full)

            (stage / relative).mkdir(
                parents=True, exist_ok=True
            )

            for attrs in sftp.listdir_attr(full):

                name = attrs.filename

                safe_relative_path(name)

                if "/" in name:
                    raise ValueError(
                        "Invalid directory entry"
                    )

                child = posixpath.join(relative, name)

                safe_relative_path(child)

                if stat.S_ISDIR(attrs.st_mode):
                    visit(child)

                elif stat.S_ISREG(attrs.st_mode):

                    remote_relative = posixpath.join(
                        experiment, child
                    )

                    self.transport.download_file(
                        remote_relative,
                        stage / child,
                    )

                    downloaded.append(child)

                else:
                    raise ValueError(
                        f"Unsupported remote file: {child}"
                    )

        try:
            check_directory(self.transport.remote_root)
            check_directory(remote)

            for relative in ("results", "logs"):
                visit(relative)

            if not downloaded:
                raise ValueError(
                    "No result or log files are available"
                )

            self.transport.download_file(
                posixpath.join(
                    experiment, "manifest.json"
                ),
                stage / "manifest.json",
            )

            if target.exists() or target.is_symlink():
                raise FileExistsError(target)

            os.rename(stage, target)

        finally:
            if stage.exists():
                shutil.rmtree(stage)

        return {
            "local_path": str(target),
            "remote_path": remote,
            "files_downloaded": len(downloaded),
            "result_files": sum(
                path.startswith("results/")
                for path in downloaded
            ),
            "log_files": sum(
                path.startswith("logs/")
                for path in downloaded
            ),
        }
