"""Configurable AF3 commands for execution inside an allocation."""

from __future__ import annotations

from pathlib import PurePosixPath
import re
import shlex


_ALLOWED = {
    "json_path",
    "output_dir",
    "job_name",
    "model_dir",
    "db_dir",
}

_PLACEHOLDER = re.compile(
    r"\{([A-Za-z_][A-Za-z0-9_]*)\}"
)


def _clean(value: str, label: str) -> str:

    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is required")

    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(f"Invalid characters in {label}")

    return value


def _absolute_path(value: str, label: str) -> PurePosixPath:

    value = _clean(value, label)
    path = PurePosixPath(value)

    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(
            f"{label} must be an absolute remote path"
        )

    return path


def render_custom_af3_command(
    command: str,
    *,
    json_path: str,
    output_dir: str,
    job_name: str | None = None,
    model_dir: str = "",
    db_dir: str = "",
) -> list[str]:
    """Render a command template as an argv list.

    A single executable receives the official AF3 arguments.
    A full template uses the user's argument convention.

    No shell expansion is performed.
    The configured executable must not submit nested jobs.
    """

    command = _clean(command, "AF3 command")

    tokens = shlex.split(command, posix=True)

    if not tokens:
        raise ValueError("Empty AF3 command")

    executable = tokens[0]

    if (
        executable.startswith("-")
        or any(c in executable for c in "{};&|<>`$")
        or (
            "/" in executable
            and not PurePosixPath(executable).is_absolute()
        )
    ):
        raise ValueError(
            "Provide an executable name or absolute path"
        )

    if PurePosixPath(executable).name in {
        "sbatch", "qsub", "bsub", "srun",
    }:
        raise ValueError(
            "Configure the AF3 runner, not a scheduler command"
        )

    if len(tokens) == 1:
        tokens.extend([
            "--json_path={json_path}",
            "--model_dir={model_dir}",
            "--db_dir={db_dir}",
            "--output_dir={output_dir}",
        ])

    input_path = _absolute_path(
        json_path, "Input JSON"
    )

    output_path = _absolute_path(
        output_dir, "Output directory"
    )

    if (
        output_path == input_path
        or output_path in input_path.parents
    ):
        raise ValueError(
            "Use a dedicated output directory"
        )

    values = {
        "json_path": str(input_path),
        "output_dir": str(output_path),
    }

    if job_name is not None:
        values["job_name"] = _clean(
            job_name, "Job name"
        )

    for key, value in (
        ("model_dir", model_dir),
        ("db_dir", db_dir),
    ):
        if not value:
            continue

        path = _absolute_path(value, key)

        if (
            output_path == path
            or output_path in path.parents
            or path in output_path.parents
        ):
            raise ValueError(
                f"Output overlaps protected directory: {key}"
            )

        values[key] = str(path)

    used = set()
    argv = [executable]

    for token in tokens[1:]:

        if token in {
            ";", "|", "||", "&&",
            "&", ">", ">>", "<",
        } or "$(" in token or "`" in token:
            raise ValueError(
                "Shell expressions are not supported"
            )

        remainder = _PLACEHOLDER.sub("", token)

        if "{" in remainder or "}" in remainder:
            raise ValueError(
                "Invalid placeholder syntax"
            )

        def substitute(match):

            key = match.group(1)

            if key not in _ALLOWED:
                raise ValueError(
                    f"Unknown placeholder: {key}"
                )

            if key not in values:
                raise ValueError(
                    f"Missing configuration: {key}"
                )

            used.add(key)

            return values[key]

        argv.append(
            _PLACEHOLDER.sub(substitute, token)
        )

    required = {"json_path", "output_dir"}

    if not required.issubset(used):
        missing = sorted(required - used)

        raise ValueError(
            "Required placeholders missing: "
            + ", ".join(missing)
        )

    return argv
