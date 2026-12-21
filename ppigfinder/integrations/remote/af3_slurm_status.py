"""Turn ``array_status`` output into one display row per Slurm task."""

from __future__ import annotations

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
