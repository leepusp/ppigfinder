"""Group AF3 predictions by size (tokens) so each group gets suitable resources.

A "size class" is a range of tokens (about one per residue) with its own
Slurm resources. Predictions are sorted from the smallest to the largest,
sent as separate submissions per class, and the smallest class goes first.

The ``davinci`` preset copies the policy of the cluster's ``af3`` wrapper
for multi-chain complexes (CPU, memory, GPU share and JAX memory fraction
by token count). It is a copy: if the cluster changes its policy, update
this table or use a custom JSON file (see ``load_custom_classes``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path


@dataclass(frozen=True)
class SizeClass:
    label: str
    max_tokens: int | None      # inclusive upper bound; None = no limit
    cpus: int
    memory: str
    walltime: str
    gres: str
    extra_args: str = ""        # appended to the custom (af3) command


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

PRESETS = {"davinci": DAVINCI_MULTIMER}


def custom_classes_path() -> Path:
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

    limits = [c.max_tokens for c in classes]

    if limits[-1] is not None or any(x is None for x in limits[:-1]) or \
            limits[:-1] != sorted(limits[:-1]):
        raise ValueError(
            "Size classes must be in increasing max_tokens order and the "
            "last one must have max_tokens null"
        )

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


def describe_plans(plans) -> str:
    lines = []

    for index, plan in enumerate(plans, start=1):
        sizes = [job_tokens(j) for j in plan.jobs]
        r = plan.resources
        lines.append(
            f"{index}. {plan.label}: {len(plan.jobs)} predictions "
            f"({min(sizes)}-{max(sizes)} tokens) · {r.cpus} CPUs · "
            f"{r.memory} · {r.walltime} · {r.gres}"
        )

    return "\n".join(lines)
