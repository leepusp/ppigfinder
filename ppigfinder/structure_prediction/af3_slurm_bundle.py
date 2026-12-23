"""Portable AF3 execution bundles for Slurm.

No cluster-specific wrapper, module, account, partition or paths.
The exported bundle does not require ppigfinder on the compute host.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from typing import Iterable

import hashlib
import json
import os
import re
import shlex
import shutil
import tempfile

from ppigfinder.integrations.af3.job_adapter import (
    normalize_protein_jobs,
)

from ppigfinder.integrations.af3.runner import (
    AF3RunnerConfig,
    build_hpc_af3_command,
)


@dataclass(frozen=True)
class AF3SlurmConfig:
    cpus: int
    memory: str
    walltime: str
    gres: str

    partition: str = ""
    account: str = ""
    qos: str = ""

    jobs_per_task: int = 1
    max_concurrent: int = 1

    activation_script: str = ""

    # When a prediction fails because the GPU memory is taken by another
    # process, wait and try again (0 = never retry).
    gpu_retries: int = 0
    gpu_retry_wait: int = 120


@dataclass(frozen=True)
class AF3SlurmBundle:
    root: Path
    remote_root: str
    job_count: int
    task_count: int


def _validate_resources(config: AF3SlurmConfig) -> None:

    for name in ("cpus", "jobs_per_task", "max_concurrent"):
        value = getattr(config, name)

        if type(value) is not int or value < 1:
            raise ValueError(f"{name} must be a positive integer")

    if type(config.gpu_retries) is not int or not 0 <= config.gpu_retries <= 50:
        raise ValueError("gpu_retries must be an integer from 0 to 50")

    if (
        type(config.gpu_retry_wait) is not int
        or not 5 <= config.gpu_retry_wait <= 3600
    ):
        raise ValueError("gpu_retry_wait must be 5 to 3600 seconds")

    if not re.fullmatch(
        r"[1-9][0-9]*[KMGTP]?",
        config.memory,
        re.IGNORECASE,
    ):
        raise ValueError(
            "Invalid Slurm memory request: fill Memory in the Submit jobs tab "
            "(for example 128G)"
        )

    if not re.fullmatch(
        r"(?:[0-9]+-)?[0-9]+:[0-5][0-9]:[0-5][0-9]",
        config.walltime,
    ):
        raise ValueError(
            "Use HH:MM:SS or D-HH:MM:SS for walltime"
        )

    if not any(int(x) for x in re.findall(r"\d+", config.walltime)):
        raise ValueError("Walltime must be greater than zero")

    if not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.:,+-]*",
        config.gres,
    ):
        raise ValueError("Configure an explicit Slurm GRES request")

    for name in ("partition", "account", "qos"):
        value = getattr(config, name)

        if value and not re.fullmatch(
            r"[A-Za-z0-9_][A-Za-z0-9_.-]*",
            value,
        ):
            raise ValueError(f"Invalid Slurm {name}")

    if config.activation_script:
        p = PurePosixPath(config.activation_script)

        if (
            not p.is_absolute()
            or p == PurePosixPath("/")
            or ".." in p.parts
            or any(
                c in config.activation_script
                for c in (chr(10), chr(13), chr(0))
            )
        ):
            raise ValueError("Invalid activation script path")


def _remote_root(value: str) -> PurePosixPath:

    path = PurePosixPath(value)

    if (
        not path.is_absolute()
        or path == PurePosixPath("/")
        or ".." in path.parts
        or value.startswith("//")
        or not re.fullmatch(r"/[A-Za-z0-9_./-]+", value)
    ):
        raise ValueError(
            "Use a dedicated absolute remote workspace "
            "with Slurm-safe path characters"
        )

    return path


def _reject_external_references(value) -> None:
    """Reject external input files not included in this bundle."""

    if isinstance(value, dict):
        for key, item in value.items():

            if (
                isinstance(key, str)
                and key.lower().endswith("path")
                and item is not None
            ):
                raise ValueError(
                    f"External AF3 file reference requires "
                    f"explicit staging: {key}"
                )

            _reject_external_references(item)

    elif isinstance(value, list):
        for item in value:
            _reject_external_references(item)


def _write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")


def _write_script(path: Path, lines: list[str]) -> None:
    _write_text(path, "\n".join(lines) + "\n")
    path.chmod(0o750)


def _write_json(path: Path, payload) -> None:
    _write_text(
        path,
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        ) + "\n",
    )


def _checksums(root: Path) -> None:

    lines = []

    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            relative = path.relative_to(root).as_posix()

            lines.append(f"{digest}  {relative}")

    _write_text(
        root / "SHA256SUMS",
        "\n".join(lines) + "\n",
    )


_GPU_BUSY = "RESOURCE_EXHAUSTED|out of memory|CUDA_ERROR_OUT_OF_MEMORY"


def _run_lines(job_id, command, result_dir, resources):
    """Shell lines that run one prediction and, optionally, retry it.

    A retry happens only when the output folder of that prediction holds a
    GPU out-of-memory message, so other failures still fail at once. The
    partial output of the failed attempt is removed before trying again.
    """

    if resources.gpu_retries == 0:
        return [
            "    if " + command + "; then",
            f"        echo 'AF3_JOB_PASS={job_id}'",
            "    else",
            "        rc=$?",
            f'        echo "AF3_JOB_FAIL={job_id} rc=$rc" >&2',
            "        failed=1",
            "    fi",
        ]

    return [
        "    attempt=0",
        "    while true; do",
        "        " + command + " && rc=0 || rc=$?",
        "        if (( rc == 0 )); then",
        f"            echo 'AF3_JOB_PASS={job_id}'",
        "            break",
        "        fi",
        f"        if (( attempt < {resources.gpu_retries} )) && "
        f"grep -rqiE '{_GPU_BUSY}' -- {result_dir} 2>/dev/null; then",
        "            attempt=$((attempt + 1))",
        f"            wait_s=$(( {resources.gpu_retry_wait} + RANDOM % 30 ))",
        f'            echo "AF3_JOB_RETRY={job_id} attempt=$attempt '
        f'wait=${{wait_s}}s (GPU memory busy)" >&2',
        f"            find {result_dir} -mindepth 1 -delete",
        '            sleep "$wait_s"',
        "            continue",
        "        fi",
        f'        echo "AF3_JOB_FAIL={job_id} rc=$rc" >&2',
        "        failed=1",
        "        break",
        "    done",
    ]


def write_af3_slurm_bundle(
    jobs: Iterable[dict],
    local_root: str | Path,
    remote_root: str,
    runner: AF3RunnerConfig,
    resources: AF3SlurmConfig,
    *,
    seeds=None,
    use_templates: bool | None = None,
) -> AF3SlurmBundle:
    """Generate an independent AF3/Slurm execution bundle.

    Does not connect, submit, execute AF3 or access a remote filesystem.
    """

    _validate_resources(resources)
    remote = _remote_root(remote_root)

    payloads = normalize_protein_jobs(
        jobs,
        seeds=seeds,
        use_templates=use_templates,
    )

    for payload in payloads:
        _reject_external_references(payload)

    local = Path(local_root).expanduser().absolute()

    if local.exists() or local.is_symlink():
        raise FileExistsError(local)

    local.parent.mkdir(parents=True, exist_ok=True)

    stage = Path(tempfile.mkdtemp(
        prefix=".af3_bundle_",
        dir=local.parent,
    ))

    try:
        for name in ("inputs", "tasks", "results", "logs"):
            (stage / name).mkdir()

        manifest_jobs = []
        task_lines = {}

        for index, payload in enumerate(payloads, start=1):

            task_id = (
                (index - 1) // resources.jobs_per_task
            ) + 1

            job_id = f"job_{index:06d}"
            json_rel = f"inputs/{job_id}.json"
            result_rel = f"results/{job_id}"

            _write_json(stage / json_rel, payload)

            argv = build_hpc_af3_command(
                runner,
                str(remote / json_rel),
                str(remote / result_rel),
                job_name=payload["name"],
            )

            if task_id not in task_lines:
                lines = [
                    "#!/usr/bin/env bash",
                    "set -Eeuo pipefail",
                    "failed=0",
                    "",
                ]

                if resources.activation_script:
                    lines.append(
                        "source " + shlex.quote(
                            resources.activation_script
                        )
                    )

                task_lines[task_id] = lines

            task_lines[task_id].extend([
                "",
                f"echo 'AF3_JOB_START={job_id}'",
                "if mkdir -- " + shlex.quote(
                    str(remote / result_rel)
                ) + "; then",
            ] + _run_lines(
                job_id,
                shlex.join(argv),
                shlex.quote(str(remote / result_rel)),
                resources,
            ) + [
                "else",
                f"    echo 'OUTPUT_EXISTS_OR_UNAVAILABLE={job_id}' >&2",
                "    failed=1",
                "fi",
            ])

            manifest_jobs.append({
                "job_id": job_id,
                "name": payload["name"],
                "array_task": task_id,
                "input": json_rel,
                "output": result_rel,
                "model_seeds": payload["modelSeeds"],
            })

        for task_id, lines in sorted(task_lines.items()):
            _write_script(
                stage / f"tasks/task_{task_id:06d}.sh",
                lines + ["", 'exit "$failed"'],
            )

        n_tasks = len(task_lines)
        concurrency = min(resources.max_concurrent, n_tasks)

        header = [
            "#!/usr/bin/env bash",
            "#SBATCH --job-name=ppig_af3",
            f"#SBATCH --array=1-{n_tasks}%{concurrency}",
            f"#SBATCH --cpus-per-task={resources.cpus}",
            f"#SBATCH --mem={resources.memory}",
            f"#SBATCH --time={resources.walltime}",
            f"#SBATCH --gres={resources.gres}",
            f"#SBATCH --output={remote}/logs/%A_%a.out",
            f"#SBATCH --error={remote}/logs/%A_%a.err",
        ]

        for key in ("partition", "account", "qos"):
            value = getattr(resources, key)

            if value:
                header.append(f"#SBATCH --{key}={value}")

        _write_script(
            stage / "run_array.sh",
            header + [
                "",
                "set -Eeuo pipefail",
                "cd -- " + shlex.quote(str(remote)),
                'id="${SLURM_ARRAY_TASK_ID:?Missing array task ID}"',
                '[[ "$id" =~ ^[1-9][0-9]*$ ]] || exit 2',
                f'(( id >= 1 && id <= {n_tasks} )) || exit 2',
                'task=$(printf "tasks/task_%06d.sh" "$id")',
                'test -f "$task"',
                'exec bash "$task"',
            ],
        )

        _write_script(
            stage / "submit.sh",
            [
                "#!/usr/bin/env bash",
                "set -Eeuo pipefail",
                "",
                'case "${1:-}" in',
                "    --validate|--submit) ;;",
                '    *) echo "Use --validate or --submit" >&2; exit 2 ;;',
                "esac",
                "",
                "cd -- " + shlex.quote(str(remote)),
                "sha256sum -c SHA256SUMS >&2",
                "mkdir -p logs results",
                "bash -n run_array.sh",
                "",
                'for task in tasks/task_*.sh; do',
                '    bash -n "$task"',
                "done",
                "",
                'case "$1" in',
                "    --validate)",
                "        sbatch --test-only run_array.sh",
                "        ;;",
                "    --submit)",
                "        sbatch --parsable run_array.sh",
                "        ;;",
                "esac",
            ],
        )

        manifest = {
            "schema_version": 1,
            "backend": runner.mode,
            "remote_root": str(remote),
            "job_count": len(payloads),
            "task_count": n_tasks,
            "array_concurrency": concurrency,
            "slurm": asdict(resources),
            "jobs": manifest_jobs,
        }

        _write_json(
            stage / "manifest.json",
            manifest,
        )

        _checksums(stage)

        if local.exists() or local.is_symlink():
            raise FileExistsError(local)

        os.rename(stage, local)

    finally:
        if stage.exists():
            shutil.rmtree(stage)

    return AF3SlurmBundle(
        root=local,
        remote_root=str(remote),
        job_count=len(payloads),
        task_count=n_tasks,
    )
