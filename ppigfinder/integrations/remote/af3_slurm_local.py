"""AF3/Slurm execution on the current HPC environment.

Reuse the existing bundle lifecycle without SSH.
Never run AF3 inference directly on the login node.
"""

from pathlib import Path
from types import SimpleNamespace

import os
import shutil
import socket
import subprocess

from .profiles import safe_relative_path
from .af3_slurm_remote import RemoteAF3Slurm, _sha256


class LocalWorkspace:
    """Restricted local filesystem workspace for Slurm bundles."""

    def __init__(self, subdir, *, home=None):

        safe_relative_path(subdir)

        self.home = Path(
            home if home is not None else Path.home()
        ).resolve()

        self.root = self.home / subdir

        self.profile = SimpleNamespace(
            host=socket.gethostname(),
            remote_subdir=subdir,
        )

        self._path(self.root)

    @property
    def remote_root(self):
        return str(self.root)

    def _path(self, path):

        candidate = Path(path)

        if not candidate.is_absolute():
            raise ValueError("Expected an absolute workspace path")

        if candidate != self.root and self.root not in candidate.parents:
            raise ValueError("Path outside HPC workspace")

        if candidate.resolve() != candidate:
            raise ValueError("Symlink or noncanonical workspace path")

        return candidate

    def _sftp_required(self):
        # Implement the filesystem contract consumed by
        # the shared bundle controller. No SSH is involved.
        return self

    def _ensure_folder(self, path):

        directory = self._path(path)

        directory.mkdir(
            mode=0o700,
            parents=True,
            exist_ok=True,
        )

    def mkdir(self, path, mode=0o700):
        self._path(path).mkdir(mode=mode)

    def lstat(self, path):
        return self._path(path).lstat()

    def listdir_attr(self, path):

        return [
            SimpleNamespace(
                filename=entry.name,
                st_mode=entry.lstat().st_mode,
            )
            for entry in self._path(path).iterdir()
        ]

    def open(self, path, mode):

        if mode == "w":
            mode = "x"

        return self._path(path).open(
            mode,
            encoding="utf-8",
        )

    def put(self, source, destination, confirm=True):

        source = Path(source)
        destination = self._path(destination)

        with source.open("rb") as inp:
            with destination.open("xb") as out:
                shutil.copyfileobj(inp, out)

        if confirm and _sha256(source) != _sha256(destination):
            raise IOError("Bundle checksum mismatch")

    def download_file(self, relative, destination):

        safe_relative_path(relative)

        source = self._path(self.root / relative)
        destination = Path(destination)

        expected = _sha256(source)

        with source.open("rb") as inp:
            with destination.open("xb") as out:
                shutil.copyfileobj(inp, out)

        if _sha256(destination) != expected:
            raise IOError("Result checksum mismatch")

    def close(self):
        pass


def execute_local(argv, *, timeout=60):

    return subprocess.run(
        list(argv),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        env={**os.environ, "LC_ALL": "C"},
        check=False,
    )


def require_slurm():

    required = (
        "sbatch",
        "squeue",
        "sinfo",
        "scancel",
        "bash",
        "sha256sum",
    )

    missing = [
        command for command in required
        if shutil.which(command) is None
    ]

    if missing:
        raise RuntimeError(
            "Slurm tools unavailable in this environment: "
            + ", ".join(missing)
            + ". Use Remote HPC instead, or configure "
            "the cluster environment."
        )


class LocalAF3Slurm(RemoteAF3Slurm):
    """Shared bundle lifecycle using the current filesystem."""

    archive_uploads = False

    def __init__(self, workspace, *, run=None):

        super().__init__(
            workspace,
            run=run or execute_local,
        )
