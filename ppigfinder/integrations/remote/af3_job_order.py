"""Remember the order in which the user listed the predictions.

Sorting by size changes the order in which predictions are submitted and
finish. The order of the original list is saved next to the downloaded
results so that the AF3 results table can be filled in that order, whatever
order the cluster ran them in.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

ORDER_FILE = "ppigfinder_job_order.json"


def order_directory() -> Path:
    return Path.home() / ".ppigfinder" / "af3-orders"


def normalize_name(name) -> str:
    """Name as AF3 writes its output folder (lower case, safe characters)."""

    return re.sub(r"[^a-z0-9_.\-]", "_", str(name).strip().lower())


def job_names(jobs) -> list:
    names = []

    for index, job in enumerate(jobs, start=1):
        name = job.get("name") if isinstance(job, dict) else None
        names.append(str(name) if name else f"job_{index}")

    return names


def save_order(jobs, label="experiment", directory=None) -> str:
    """Write the original order of ``jobs``; return the file path."""

    directory = Path(directory) if directory else order_directory()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe = normalize_name(label) or "experiment"
    path = directory / f"{safe}-{stamp}.json"
    path.write_text(
        json.dumps({"order": job_names(jobs)}, indent=0),
        encoding="utf-8",
    )

    return str(path)


def copy_order(order_file, target_dir) -> bool:
    """Copy a saved order file into a downloaded results folder."""

    if not order_file or not Path(order_file).is_file():
        return False

    target = Path(target_dir)

    if not target.is_dir():
        return False

    (target / ORDER_FILE).write_text(
        Path(order_file).read_text(encoding="utf-8"), encoding="utf-8"
    )

    return True


def load_order(root, max_depth=3) -> dict:
    """Map normalized job name -> position, from the order files under root.

    Several downloaded parts of one submission carry the same list, so the
    first valid file found decides. Returns {} when there is none.
    """

    root = Path(root)
    found = []

    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).relative_to(root).parts)

        if depth >= max_depth:
            dirnames[:] = []

        if ORDER_FILE in filenames:
            found.append(Path(dirpath) / ORDER_FILE)

    for path in sorted(found):
        try:
            names = json.loads(path.read_text(encoding="utf-8"))["order"]
        except (OSError, ValueError, KeyError, TypeError):
            continue

        return {
            normalize_name(n): i
            for i, n in reversed(list(enumerate(names)))
        }

    return {}


def sort_dirs(dirs, order) -> list:
    """Job folders in the original order; unknown ones last, by path."""

    if not order:
        return list(dirs)

    big = len(order)

    return sorted(
        dirs,
        key=lambda p: (
            order.get(normalize_name(Path(p).name), big),
            str(p).lower(),
        ),
    )
