"""Split a large AF3 job list into several Slurm submissions.

Slurm limits the size of one job array (MaxArraySize, 1001 by default).
Large screens, such as a whole interactome, are therefore sent as several
independent experiments. Each one is its own verified bundle and its own
``sbatch`` array; Slurm queues all of them and the per-user limits of the
cluster decide how many run at once.
"""

from __future__ import annotations

from dataclasses import replace
from math import ceil
from pathlib import Path
import tempfile

from ppigfinder.structure_prediction.af3_slurm_bundle import (
    write_af3_slurm_bundle,
)

DEFAULT_MAX_ARRAY_TASKS = 1000


def task_count(job_count: int, jobs_per_task: int) -> int:
    return ceil(job_count / max(1, jobs_per_task))


def split_jobs(jobs, jobs_per_task: int, max_tasks: int):
    """Return consecutive parts, each with at most ``max_tasks`` array tasks."""

    jobs = list(jobs)
    per_part = max(1, jobs_per_task) * max(1, max_tasks)

    return [
        jobs[start:start + per_part]
        for start in range(0, len(jobs), per_part)
    ] or [[]]


def part_name(name: str, index: int, total: int) -> str:
    """Experiment folder name of part ``index`` (1-based)."""

    if total <= 1:
        return name

    return f"{name}_part{index:02d}"


def submit_in_parts(
    controller,
    parts,
    name,
    runner,
    resources,
    *,
    seeds=None,
    use_templates=None,
    submit=True,
    report=lambda message: None,
    workdir=None,
    on_record=None,
):
    """Upload, verify and (optionally) submit every part, one after another.

    Returns one record per finished part. If a part fails, the exception
    names the parts that were already finished so nothing is submitted twice.
    """

    total = len(parts)
    done = []
    base = Path(
        workdir
        or Path.home() / ".ppigfinder" / "af3-bundles"
    )
    base.mkdir(parents=True, exist_ok=True, mode=0o700)

    for index, item in enumerate(parts, start=1):

        # A part is either a plain list of jobs or a PartPlan carrying its
        # own resources, runner and size-class label.
        jobs = getattr(item, "jobs", item)
        part_resources = getattr(item, "resources", None) or resources
        part_runner = getattr(item, "runner", None) or runner
        label = getattr(item, "label", "")

        experiment = part_name(name, index, total)

        try:
            report(
                f"PART {index}/{total}: preparing {len(jobs)} predictions "
                f"as {experiment}" + (f" [{label}]" if label else "")
            )

            directory = Path(
                tempfile.mkdtemp(prefix="experiment-", dir=base)
            )

            bundle = write_af3_slurm_bundle(
                jobs,
                directory / experiment,
                controller.bundle_path(experiment),
                part_runner,
                part_resources,
                seeds=seeds,
                use_templates=use_templates,
            )

            receipt = controller.upload_bundle(bundle.root, experiment)

            job_id = None

            if submit:
                job_id = controller.submit(receipt, confirm=True)

            record = {
                "group": name,
                "experiment": experiment,
                "part": index,
                "parts": total,
                "jobs": len(jobs),
                "tasks": bundle.task_count,
                "job_id": job_id,
                "size_class": label,
                "remote_root": receipt.remote_root,
                "local_bundle": str(bundle.root),
            }

            done.append(record)

            if on_record is not None:
                try:
                    on_record(record)
                except Exception as exc:  # history must never block a run
                    report(f"HISTORY_NOT_SAVED: {exc}")

            report(
                f"PART {index}/{total}: {experiment} "
                + (f"SLURM_JOB_ID={job_id}" if submit else "uploaded")
            )

        except Exception as exc:

            finished = ", ".join(
                f"{r['experiment']}"
                + (f" (job {r['job_id']})" if r["job_id"] else "")
                for r in done
            ) or "none"

            raise RuntimeError(
                f"Part {index} of {total} ({experiment}) failed: {exc}. "
                f"Already finished: {finished}. "
                "Do not resubmit those parts."
            ) from exc

    return done


def parse_job_ids(text: str):
    """Accept one Slurm job ID or several separated by commas or spaces."""

    ids = [item for item in text.replace(",", " ").split() if item]

    if not ids or any(not item.isdigit() or item[0] == "0" for item in ids):
        raise ValueError("Expected a numeric Slurm job ID")

    return ids


def merge_status(results):
    """Combine several ``array_status`` results into one."""

    merged = {
        "job_id": ",".join(str(r.get("job_id", "")) for r in results),
        "queue": [],
        "accounting": [],
        "accounting_available": all(
            r.get("accounting_available", True) for r in results
        ),
        "accounting_error": "; ".join(
            r["accounting_error"] for r in results
            if r.get("accounting_error")
        ),
    }

    for result in results:
        merged["queue"].extend(result.get("queue", []))
        merged["accounting"].extend(result.get("accounting", []))

    return merged
