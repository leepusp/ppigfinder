"""Build and (on explicit request) launch official AF3, Docker or an AF3 wrapper.

No upstream inference implementation or model weights are bundled. Inputs use
native alphafold3 JSON, not the AlphaFold Server list dialect. Never silently
submit to a scheduler: remote queues use a separate optional execution adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys

from .schema import load_native_json


@dataclass(frozen=True)
class AF3RunnerConfig:
    mode: str = "wrapper"  # official, docker, wrapper
    model_dir: str = ""
    db_dir: str = ""
    script: str = ""  # path to upstream run_alphafold.py (official)
    python: str = ""  # interpreter in the separately installed AF3 environment
    docker_image: str = "alphafold3"
    docker_command: str = "docker"
    wrapper_command: str = "af3"
    apptainer_command: str = "apptainer"
    apptainer_image: str = ""
    container_python: str = "python"
    container_script: str = "/app/alphafold/run_alphafold.py"
    docker_gpu_request: str = ""
    custom_command: str = ""



def _binary(value: str) -> str | None:
    if not value.strip():
        return None
    return shutil.which(value) or (str(Path(value).expanduser().resolve()) if Path(value).expanduser().is_file() else None)


def _dir(path: str, name: str) -> Path:
    if not path.strip():
        raise ValueError(f"{name} is required; configure it outside the repository")
    p = Path(path).expanduser().resolve()
    if not p.is_dir():
        raise ValueError(f"{name} does not exist: {p}")
    return p


def build_af3_command(config: AF3RunnerConfig, input_json: str | Path, output_dir: str | Path) -> list[str]:
    """Dry-run preflight and produce shell-free argv; no side effects."""
    input_path = Path(input_json).expanduser().resolve()
    job = load_native_json(input_path)
    out = Path(output_dir).expanduser().resolve()
    if not str(output_dir).strip():
        raise ValueError("Output directory is required")
    if out == input_path or out == input_path.parent:
        raise ValueError("Use a dedicated output directory separate from the input JSON")
    if out.exists() and not out.is_dir():
        raise ValueError(f"Output path is not a directory: {out}")

    if config.mode == "official":
        script = Path(config.script).expanduser().resolve()
        if not config.script or not script.is_file():
            raise ValueError("Official AF3 script path must point to run_alphafold.py")
        if script.name != "run_alphafold.py":
            raise ValueError("Expected the official script named run_alphafold.py")
        python_exe = _binary(config.python or sys.executable)
        if not python_exe:
            raise ValueError("Python interpreter for AF3 not found")
        model_dir = _dir(config.model_dir, "AF3 model directory")
        db_dir = _dir(config.db_dir, "AF3 database directory")
        return [python_exe, str(script), f"--json_path={input_path}",
                f"--model_dir={model_dir}", f"--db_dir={db_dir}", f"--output_dir={out}"]

    if config.mode == "docker":
        docker_exe = _binary(config.docker_command)
        if not docker_exe:
            raise ValueError("Docker CLI is not available")
        model_dir = _dir(config.model_dir, "AF3 model directory")
        db_dir = _dir(config.db_dir, "AF3 database directory")
        if not config.docker_image or config.docker_image.startswith("-"):
            raise ValueError("Docker image name must be provided")
        return [docker_exe, "run", "--rm", "--gpus", "all",
                "--mount", f"type=bind,src={input_path.parent},dst=/ppig_input,readonly",
                "--mount", f"type=bind,src={out},dst=/ppig_output",
                "--mount", f"type=bind,src={model_dir},dst=/ppig_models,readonly",
                "--mount", f"type=bind,src={db_dir},dst=/ppig_databases,readonly",
                config.docker_image, "python", "run_alphafold.py",
                f"--json_path=/ppig_input/{input_path.name}",
                "--model_dir=/ppig_models", "--db_dir=/ppig_databases",
                "--output_dir=/ppig_output"]

    if config.mode == "wrapper":
        cmd = _binary(config.wrapper_command)
        if not cmd:
            raise ValueError("AF3 wrapper is not available; configure wrapper_command or use manual Server export")
        return [cmd, "--json-path", str(input_path), "--job-name", job["name"],
                "--workdir", str(out), "--stage", "all", "--executor", "local"]

    raise ValueError(f"Unknown AF3 runner mode: {config.mode!r}")


def run_af3(config: AF3RunnerConfig, input_json: str | Path, output_dir: str | Path, *, execute: bool = False) -> list[str] | subprocess.CompletedProcess:
    """Default is preview; explicit execute=True runs one local/container process."""
    argv = build_af3_command(config, input_json, output_dir)
    if not execute:
        return argv
    out = Path(output_dir).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    # No shell, no arbitrary module commands, no nested scheduler submission.
    return subprocess.run(argv, check=True)


def _hpc_path(value: str, label: str) -> PurePosixPath:
    """Validate remote path syntax without accessing local storage."""

    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be configured")

    if any(c in value for c in (chr(10), chr(13), chr(0))):
        raise ValueError(f"Invalid {label}")

    path = PurePosixPath(value)

    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(
            f"{label} must be an absolute remote POSIX path"
        )

    if path == PurePosixPath("/"):
        raise ValueError(f"{label} cannot be the filesystem root")

    return path


def _hpc_executable(value: str, label: str) -> str:
    """Accept one executable name or an absolute executable path."""

    if not value or not value.strip() or value.startswith("-"):
        raise ValueError(f"{label} must be configured")

    if any(c in value for c in (chr(10), chr(13), chr(0))):
        raise ValueError(f"Invalid {label}")

    if "/" in value:
        return str(_hpc_path(value, label))

    if any(c.isspace() for c in value):
        raise ValueError(
            f"{label} must contain one executable, not a shell command"
        )

    return value


def build_hpc_af3_command(
    config: AF3RunnerConfig,
    input_json: str,
    output_dir: str,
    *,
    job_name: str | None = None,
) -> list[str]:
    """Build AF3 argv for a remote Linux execution environment.

    This does not inspect local files, execute commands, submit jobs
    or assume any institutional wrapper.

    The caller must validate files and executables on the target host
    and execute the command inside an appropriate allocation.
    """

    if config.mode == "custom":
        from .custom_command import render_custom_af3_command

        return render_custom_af3_command(
            config.custom_command,
            json_path=str(input_json),
            output_dir=str(output_dir),
            job_name=job_name,
            model_dir=config.model_dir,
            db_dir=config.db_dir,
        )


    job = _hpc_path(input_json, "AF3 input JSON")
    output = _hpc_path(output_dir, "AF3 output directory")
    models = _hpc_path(config.model_dir, "AF3 model directory")
    databases = _hpc_path(config.db_dir, "AF3 database directory")

    if job.suffix.lower() != ".json":
        raise ValueError("Expected a JSON input file")

    if output == job or output == job.parent:
        raise ValueError("Use a dedicated output directory")

    for protected in (models, databases):
        if (
            output == protected
            or protected in output.parents
            or output in protected.parents
        ):
            raise ValueError(
                "Output must not overlap models or databases"
            )

    def af3_args(json_path, model_dir, db_dir, out_dir):
        return [
            f"--json_path={json_path}",
            f"--model_dir={model_dir}",
            f"--db_dir={db_dir}",
            f"--output_dir={out_dir}",
        ]

    if config.mode == "official":
        script = _hpc_path(config.script, "Official AF3 script")

        if script.name != "run_alphafold.py":
            raise ValueError("Expected official run_alphafold.py")

        python = _hpc_executable(
            config.python, "AF3 Python interpreter"
        )

        return [
            python,
            str(script),
            *af3_args(job, models, databases, output),
        ]

    mounts = [
        (job.parent, "/ppig_input", "ro"),
        (output, "/ppig_output", "rw"),
        (models, "/ppig_models", "ro"),
        (databases, "/ppig_databases", "ro"),
    ]

    container_script = _hpc_path(
        config.container_script, "Container AF3 script"
    )

    if container_script.name != "run_alphafold.py":
        raise ValueError("Expected official AF3 container script")

    inner = [
        _hpc_executable(config.container_python, "Container Python"),
        str(container_script),
        *af3_args(
            f"/ppig_input/{job.name}",
            "/ppig_models",
            "/ppig_databases",
            "/ppig_output",
        ),
    ]

    if config.mode == "docker":
        executable = _hpc_executable(
            config.docker_command, "Docker executable"
        )

        image = config.docker_image

        if (
            not image
            or image.startswith("-")
            or any(c.isspace() for c in image)
        ):
            raise ValueError("Configure a valid Docker image")

        gpu_request = config.docker_gpu_request.strip()

        if not gpu_request or gpu_request.lower() == "all":
            raise ValueError(
                "Configure explicit GPU access for the target allocation"
            )

        if any(c in gpu_request for c in (chr(10), chr(13), chr(0))):
            raise ValueError("Invalid Docker GPU request")

        argv = [
            executable, "run", "--rm",
            "--gpus", gpu_request,
        ]

        for source, target, access in mounts:
            if "," in str(source):
                raise ValueError("Unsupported comma in mount path")

            mount = f"type=bind,src={source},dst={target}"

            if access == "ro":
                mount += ",readonly"

            argv.extend(["--mount", mount])

        return [*argv, image, *inner]

    if config.mode == "apptainer":
        executable = _hpc_executable(
            config.apptainer_command,
            "Apptainer or Singularity executable",
        )

        image = _hpc_path(
            config.apptainer_image, "AF3 container image"
        )

        argv = [executable, "exec", "--nv"]

        for source, target, access in mounts:
            if any(c in str(source) for c in (":", ",")):
                raise ValueError("Unsupported container bind path")

            argv.extend([
                "--bind",
                f"{source}:{target}:{access}",
            ])

        return [*argv, str(image), *inner]

    raise ValueError(
        f"Unsupported portable HPC backend: {config.mode!r}"
    )
