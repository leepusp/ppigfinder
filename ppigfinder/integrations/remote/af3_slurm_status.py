"""Turn ``array_status`` output into one display row per Slurm task."""

from __future__ import annotations

import re

IN_PROGRESS = {
    "PENDING", "RUNNING", "CONFIGURING", "COMPLETING",
    "SUSPENDED", "REQUEUED", "RESIZING",
}


def status_rows(status):
    """Return rows of job_id, state, exit_code, elapsed and outcome.

    The live queue wins over accounting. A task is successful only when
    Slurm reports COMPLETED with exit code 0:0; leaving the queue is not
    evidence of success.
    """
    rows = {}

    for item in status.get("accounting", []):
        rows[item["job_id"]] = {
            "job_id": item["job_id"],
            "state": (item["state"].split() or ["UNKNOWN"])[0],
            "exit_code": item.get("exit_code", ""),
            "elapsed": item.get("elapsed", ""),
        }

    for item in status.get("queue", []):
        row = rows.setdefault(
            item["job_id"], {"job_id": item["job_id"], "elapsed": ""}
        )
        row["state"] = item["state"]

    for row in rows.values():
        if row["state"] in IN_PROGRESS:
            row["exit_code"] = ""
            row["outcome"] = "In progress"
        elif row["state"] == "COMPLETED" and row["exit_code"] == "0:0":
            row["outcome"] = "Success"
        else:
            row["outcome"] = "Not successful"

    return _drop_covered_ranges(list(rows.values()))


def _expand(job_id):
    """("96568_[2-4,7%1]") -> ("96568", [2, 3, 4, 7]); None if not a range."""
    match = _RANGE.search(str(job_id))

    if not match:
        return None

    tasks = []

    for part in match.group(1).split(","):
        part = part.strip()

        if "-" in part:
            low, _, high = part.partition("-")

            try:
                tasks.extend(range(int(low), int(high) + 1))
            except ValueError:
                return None

        elif part.isdigit():
            tasks.append(int(part))

    base = str(job_id)[:match.start()]
    return base, tasks


def _compact(tasks):
    runs = []

    for task in sorted(tasks):
        if runs and task == runs[-1][1] + 1:
            runs[-1][1] = task
        else:
            runs.append([task, task])

    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def _drop_covered_ranges(rows):
    """Slurm lists pending tasks both as a range (squeue) and one by one
    (sacct); count each task once."""
    single = {}

    for row in rows:
        match = re.fullmatch(r"(.+)_(\d+)", str(row["job_id"]))

        if match:
            single.setdefault(match.group(1), set()).add(int(match.group(2)))

    kept = []

    for row in rows:
        expanded = _expand(row["job_id"])

        if expanded is None:
            kept.append(row)
            continue

        base, tasks = expanded
        left = [t for t in tasks if t not in single.get(base, set())]

        if not left:
            continue

        if len(left) != len(tasks):
            row = dict(row, job_id=f"{base}_[{_compact(left)}]")

        kept.append(row)

    return kept


_RANGE = re.compile(r"_\[([0-9,\-\s]+)(?:%\d+)?\]$")


def task_multiplicity(job_id):
    """Number of array tasks a row stands for ("96568_[2-1000%1]" -> 999)."""
    match = _RANGE.search(str(job_id))

    if not match:
        return 1

    total = 0

    for part in match.group(1).split(","):
        part = part.strip()

        if "-" in part:
            low, _, high = part.partition("-")

            try:
                total += max(0, int(high) - int(low) + 1)
            except ValueError:
                total += 1

        elif part:
            total += 1

    return total or 1


def state_counts(rows):
    """Tasks per outcome, counting pending ranges by their size."""
    counts = {"running": 0, "pending": 0, "completed": 0, "failed": 0}

    for row in rows:
        n = task_multiplicity(row["job_id"])
        state = row["state"]

        if state == "PENDING":
            counts["pending"] += n
        elif state in IN_PROGRESS:
            counts["running"] += n
        elif row.get("outcome") == "Success":
            counts["completed"] += n
        else:
            counts["failed"] += n

    return counts


def summary_text(rows):
    counts = state_counts(rows)
    total = sum(counts.values())

    return (
        f"{total} tasks: {counts['completed']} completed · "
        f"{counts['running']} running · {counts['pending']} pending · "
        f"{counts['failed']} not successful"
    )
