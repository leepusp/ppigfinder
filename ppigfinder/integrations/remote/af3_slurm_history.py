"""Local memory of AF3 Slurm submissions.

Each uploaded or submitted bundle is recorded in a small JSON file so the
Monitor tab can find the Slurm job IDs and the local bundle folders again
after the program was closed. The file holds no passwords or keys.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

MAX_RECORDS = 1000
_LOCK = threading.Lock()


def default_history_path() -> Path:
    override = os.environ.get("PPIGFINDER_AF3_HISTORY")

    if override:
        return Path(override)

    return Path.home() / ".ppigfinder" / "af3-submissions.json"


def _read(path: Path) -> list:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    records = data.get("records") if isinstance(data, dict) else None
    return [r for r in (records or []) if isinstance(r, dict)]


def _write(path: Path, records: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle, temp = tempfile.mkstemp(
        prefix=".af3-submissions-", dir=str(path.parent)
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump({"version": 1, "records": records}, stream, indent=1)
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        os.replace(temp, path)
    except Exception:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def _key(record: dict):
    return (
        record.get("host", ""),
        record.get("user", ""),
        record.get("remote_root", ""),
    )


def add_record(record: dict, path=None) -> None:
    """Insert or update a record (same host, user and remote folder)."""

    path = Path(path) if path else default_history_path()
    record = dict(record)
    record.setdefault(
        "created", datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    with _LOCK:
        records = _read(path)

        for index, old in enumerate(records):
            if _key(old) == _key(record):
                merged = dict(old)
                merged.update(
                    {k: v for k, v in record.items() if v not in (None, "")}
                )
                records[index] = merged
                break
        else:
            records.append(record)

        _write(path, records[-MAX_RECORDS:])


def load_records(host=None, user=None, path=None) -> list:
    path = Path(path) if path else default_history_path()
    records = _read(path)

    if host:
        records = [r for r in records if r.get("host") == host]

    if user:
        records = [r for r in records if r.get("user") == user]

    return records


def group_submissions(records) -> list:
    """Group parts of one split submission; newest first."""

    groups = {}

    for record in records:
        key = (
            record.get("host", ""),
            record.get("user", ""),
            record.get("group") or record.get("experiment", ""),
        )
        group = groups.setdefault(
            key,
            {
                "group": key[2],
                "host": key[0],
                "user": key[1],
                "created": record.get("created", ""),
                "records": [],
            },
        )
        group["records"].append(record)
        group["created"] = max(group["created"], record.get("created", ""))

    result = []

    for group in groups.values():
        group["records"].sort(key=lambda r: (r.get("part") or 1))
        group["job_ids"] = [
            str(r["job_id"]) for r in group["records"] if r.get("job_id")
        ]
        group["jobs"] = sum(int(r.get("jobs") or 0) for r in group["records"])
        group["label"] = (
            f"{group['group']}  ·  {len(group['records'])} "
            f"submission{'s' if len(group['records']) != 1 else ''}  ·  "
            f"{group['jobs']} predictions  ·  {group['created'][:16].replace('T', ' ')}"
        )
        result.append(group)

    result.sort(key=lambda g: g["created"], reverse=True)
    return result
