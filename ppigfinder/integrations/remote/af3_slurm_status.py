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

    return list(rows.values())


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
