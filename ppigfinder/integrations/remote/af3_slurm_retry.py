"""Find the predictions of failed Slurm tasks so they can be sent again.

Works only from the local bundle written at submission time (its
``manifest.json`` and ``inputs/job_NNNNNN.json``); nothing is read from or
sent to the cluster.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

_TASK = re.compile(r"^(\d+)_(\d+)$")


def failed_tasks(rows, job_id):
    """Array task numbers of ``job_id`` that ended without success.

    Rows still pending or running, and aggregated ranges such as
    ``96568_[2-1000%1]``, are not failures.
    """

    failed = set()

    for row in rows:
        match = _TASK.match(str(row.get("job_id", "")).strip())

        if (
            match
            and match.group(1) == str(job_id)
            and row.get("outcome") == "Not successful"
        ):
            failed.add(int(match.group(2)))

    return failed


def load_failed_jobs(local_bundle, tasks):
    """Native AF3 payloads of the predictions that belong to ``tasks``."""

    root = Path(local_bundle)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    tasks = set(tasks)
    payloads = []

    for item in manifest.get("jobs", []):
        if item.get("array_task") in tasks:
            payloads.append(
                json.loads((root / item["input"]).read_text(encoding="utf-8"))
            )

    return payloads
