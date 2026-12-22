"""Group AF3 predictions by size (tokens) so each group gets suitable resources.

A "size class" is a range of tokens (about one per residue) with its own
Slurm resources. Predictions are sorted from the smallest to the largest,
sent as separate submissions per class, and the smallest class goes first.

Nothing here is specific to one cluster: the classes are defined by the
user (table in the GUI, stored in ``~/.ppigfinder/af3-size-classes.json``).
The built-in presets are only starting points; ``davinci`` is a copy of the
policy of that cluster's ``af3`` wrapper and may be outdated.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class SizeClass:
    label: str
    max_tokens: int | None      # inclusive upper bound; None = no limit
    cpus: int
    memory: str
    walltime: str
    gres: str
    extra_args: str = ""        # appended to the custom command (optional)
    partition: str = ""         # blank = the Partition field of the form


# Source: /home/public/davinci/bin/af3 (resource_policy "multimer" and
# xla_policy, with xla_min_multimer_fraction 0.50), read on 2026-12-21.
DAVINCI_MULTIMER = (
    SizeClass("up to 700 tokens", 700, 8, "128G", "8-00:00:00", "shard:50",
              "--xla-mem-fraction 0.50 --xla-preallocate true"),
    SizeClass("701-900 tokens", 900, 8, "160G", "8-00:00:00", "shard:50",
              "--xla-mem-fraction 0.50 --xla-preallocate true"),
    SizeClass("901-1000 tokens", 1000, 10, "192G", "8-00:00:00", "shard:50",
              "--xla-mem-fraction 0.50 --xla-preallocate true"),
    SizeClass("1001-1300 tokens", 1300, 12, "256G", "8-00:00:00", "shard:80",
              "--xla-mem-fraction 0.80 --xla-preallocate true"),
    SizeClass("over 1300 tokens", None, 16, "384G", "8-00:00:00", "shard:100",
              "--xla-mem-fraction 0.95 --xla-preallocate true"),
)

# Generic starting point: values are placeholders to be edited for the
# user's own cluster.
EXAMPLE = (
    SizeClass("up to 500 tokens", 500, 4, "64G", "04:00:00", "gpu:1"),
    SizeClass("501-1000 tokens", 1000, 8, "128G", "12:00:00", "gpu:1"),
    SizeClass("over 1000 tokens", None, 16, "256G", "2-00:00:00", "gpu:1"),
)

# label shown in the GUI -> classes
PRESETS = {
    "Example (edit for your cluster)": EXAMPLE,
    "davinci (af3 wrapper policy for complexes)": DAVINCI_MULTIMER,
}


def validate_classes(classes) -> None:
    """Raise ValueError with a clear message if the table is unusable."""

    from ppigfinder.structure_prediction.af3_slurm_bundle import (
        AF3SlurmConfig,
        _validate_resources,
    )

    classes = tuple(classes)

    if not classes:
        raise ValueError("Define at least one size class")

    limits = [c.max_tokens for c in classes]

    if any(x is not None and (type(x) is not int or x < 1) for x in limits):
        raise ValueError("'Up to tokens' must be a positive whole number")

    if limits[-1] is not None or any(x is None for x in limits[:-1]):
        raise ValueError(
            "Only the last class may have no token limit, and it must"
        )

    bounded = limits[:-1]

    if any(b <= a for a, b in zip(bounded, bounded[1:])):
        raise ValueError("Token limits must increase from top to bottom")

    for item in classes:
        try:
            _validate_resources(AF3SlurmConfig(
                cpus=item.cpus, memory=item.memory,
                walltime=item.walltime, gres=item.gres,
                partition=item.partition,
            ))
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Class '{item.label}': {exc}") from exc


def class_label(index: int, limits) -> str:
    """Readable name of class ``index`` given every class's upper limit."""

    limit = limits[index]
    previous = limits[index - 1] if index > 0 else None

    if limit is None:
        return "all sizes" if index == 0 else f"over {previous} tokens"

    if previous is None:
        return f"up to {limit} tokens"

    return f"{previous + 1}-{limit} tokens"


def build_classes(rows):
    """Turn table rows (strings) into validated SizeClass objects.

    Each row: (max_tokens, partition, cpus, memory, walltime, gres, extra).
    A blank max_tokens means "no limit".
    """

    parsed = []

    for number, row in enumerate(rows, start=1):
        row = [str(x).strip() for x in row] + [""] * (7 - len(row))
        limit, partition, cpus, memory, walltime, gres, extra = row[:7]

        try:
            max_tokens = int(limit) if limit else None
            cpu_count = int(cpus)
        except ValueError as exc:
            raise ValueError(
                f"Row {number}: 'Up to tokens' and CPUs must be whole numbers"
            ) from exc

        parsed.append((max_tokens, partition, cpu_count, memory,
                       walltime, gres, extra))

    limits = [r[0] for r in parsed]
    classes = tuple(
        SizeClass(class_label(i, limits), r[0], r[2], r[3], r[4], r[5],
                  r[6], r[1])
        for i, r in enumerate(parsed)
    )
    validate_classes(classes)
    return classes


def save_classes(classes, path=None) -> None:
    validate_classes(classes)
    path = Path(path) if path else custom_classes_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.write_text(
        json.dumps([asdict(c) for c in classes], indent=1),
        encoding="utf-8",
    )


def custom_classes_path() -> Path:
    import os

    override = os.environ.get("PPIGFINDER_AF3_SIZE_CLASSES")

    if override:
        return Path(override)

    return Path.home() / ".ppigfinder" / "af3-size-classes.json"


def load_custom_classes(path=None):
    """Read classes from JSON: a list of objects with the SizeClass fields.

    Returns an empty tuple if the file does not exist. Raises ValueError for
    an invalid file so a typo never silently falls back to other resources.
    """

    path = Path(path) if path else custom_classes_path()

    if not path.is_file():
        return ()

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        classes = tuple(SizeClass(**item) for item in data)
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError(f"Invalid size classes file {path}: {exc}") from exc

    if not classes:
        raise ValueError(f"Size classes file {path} is empty")

    validate_classes(classes)

    return classes


def job_tokens(job) -> int:
    """Tokens of one normalized native AF3 job (residues x copies)."""

    total = 0

    for entity in job.get("sequences", []):
        for kind in ("protein", "rna", "dna"):
            item = entity.get(kind)

            if not item:
                continue

            ids = item.get("id", "A")
            copies = len(ids) if isinstance(ids, list) else 1
            total += copies * len(item.get("sequence", ""))

    return total


def choose_class(tokens: int, classes) -> SizeClass:
    for item in classes:
        if item.max_tokens is None or tokens <= item.max_tokens:
            return item

    return classes[-1]


@dataclass
class PartPlan:
    """One submission: its jobs and, optionally, its own resources/runner."""

    jobs: list
    resources: object = None
    runner: object = None
    label: str = ""


def plan_by_size(jobs, classes, resources, runner, max_tasks):
    """Return PartPlans: classes small to large, jobs sorted inside each.

    ``resources`` (AF3SlurmConfig) and ``runner`` (AF3RunnerConfig) are the
    form values; each class replaces CPUs, memory, walltime and GRES and
    appends its extra arguments to the custom command.
    """

    buckets = {id(c): [] for c in classes}

    for job in jobs:
        buckets[id(choose_class(job_tokens(job), classes))].append(job)

    per_part = max(1, resources.jobs_per_task) * max(1, max_tasks)
    plans = []

    for item in classes:
        members = sorted(buckets[id(item)], key=job_tokens)

        if not members:
            continue

        class_resources = replace(
            resources,
            cpus=item.cpus,
            memory=item.memory,
            walltime=item.walltime,
            gres=item.gres,
            partition=item.partition or resources.partition,
        )

        class_runner = runner

        if item.extra_args:
            command = (runner.custom_command or "").strip()
            class_runner = replace(
                runner, custom_command=f"{command} {item.extra_args}".strip()
            )

        for start in range(0, len(members), per_part):
            plans.append(PartPlan(
                jobs=members[start:start + per_part],
                resources=class_resources,
                runner=class_runner,
                label=item.label,
            ))

    return plans


def plan_sorted(jobs, resources, runner, max_tasks):
    """Smallest first, same resources for everyone (no table needed)."""

    ordered = sorted(jobs, key=job_tokens)
    per_part = max(1, resources.jobs_per_task) * max(1, max_tasks)

    return [
        PartPlan(
            jobs=ordered[start:start + per_part],
            resources=resources,
            runner=runner,
            label="sorted by size",
        )
        for start in range(0, len(ordered), per_part)
    ] or [PartPlan(jobs=[], resources=resources, runner=runner,
                   label="sorted by size")]


def suggest_classes(jobs, count, defaults, reference=None):
    """Propose ``count`` classes from the tokens of the loaded predictions.

    Limits are quantiles of the real size distribution, rounded up to a
    multiple of 100 tokens. Without ``reference`` every class starts with
    ``defaults`` (a SizeClass holding the user's form values). With a
    ``reference`` table (any list of SizeClass, e.g. a preset), each class
    takes the resources that the reference gives to the largest prediction
    that falls in it, so memory, CPUs, walltime and GRES grow with size.
    """

    sizes = sorted(job_tokens(j) for j in jobs)
    count = max(1, int(count))

    if not sizes or count == 1:
        limits = [None]
    else:
        limits = []

        for i in range(1, count):
            value = sizes[min(len(sizes) - 1, (len(sizes) * i) // count)]
            rounded = max(100, -(-value // 100) * 100)

            if not limits or rounded > limits[-1]:
                limits.append(rounded)

        limits.append(None)

    result = []
    lower = 0

    for i, limit in enumerate(limits):
        base = replace(
            defaults,
            label=class_label(i, limits) if len(limits) > 1 else "all sizes",
            max_tokens=limit,
        )

        if reference and sizes:
            inside = [
                t for t in sizes
                if t > lower and (limit is None or t <= limit)
            ]
            top = max(inside) if inside else (limit or lower or sizes[-1])
            ref = choose_class(top, reference)
            base = replace(
                base,
                cpus=ref.cpus,
                memory=ref.memory,
                walltime=ref.walltime,
                gres=ref.gres,
                extra_args=ref.extra_args,
                partition=ref.partition or defaults.partition,
            )

        result.append(base)

        if limit is not None:
            lower = limit

    return tuple(result)


def size_summary(jobs) -> str:
    sizes = sorted(job_tokens(j) for j in jobs)

    if not sizes:
        return "no predictions"

    return (
        f"{len(sizes)} predictions · tokens min {sizes[0]} · "
        f"median {sizes[len(sizes) // 2]} · max {sizes[-1]}"
    )


def describe_plans(plans) -> str:
    lines = []

    for index, plan in enumerate(plans, start=1):
        sizes = [job_tokens(j) for j in plan.jobs]
        r = plan.resources
        lines.append(
            f"{index}. {plan.label}: {len(plan.jobs)} predictions "
            f"({min(sizes)}-{max(sizes)} tokens) · {r.cpus} CPUs · "
            f"{r.memory} · {r.walltime} · {r.gres}"
            + (f" · partition {r.partition}" if r.partition else "")
        )

    return "\n".join(lines)
