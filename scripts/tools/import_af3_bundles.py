"""Register extracted AF3 bundles (made by someone else) in the local history.

Usage:
  python scripts/tools/import_af3_bundles.py --host davinci.icb.usp.br \
      --user ccalomeno --root C:\\Users\\me\\goka_bundles \
      af3_x_part01=96568 af3_x_part02=96571

Each NAME is a folder under --root holding manifest.json and inputs/.
Nothing is sent anywhere; only ~/.ppigfinder/af3-submissions.json changes.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from ppigfinder.integrations.remote import af3_slurm_history as history


def import_bundles(host, user, root, pairs, path=None):
    root = Path(root)
    done = []

    for name, job_id in pairs:
        if not re.fullmatch(r"[0-9]+", str(job_id)):
            raise ValueError(f"job ID must be a number: {job_id!r}")

        bundle = root / name
        manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
        match = re.match(r"(.+)_part(\d+)$", name)
        group = match.group(1) if match else name
        part = int(match.group(2)) if match else 1
        parts = sum(
            1 for other, _ in pairs
            if re.match(re.escape(group) + r"_part\d+$", other)
        ) or 1

        history.add_record({
            "host": host,
            "user": user,
            "group": group,
            "experiment": name,
            "part": part,
            "parts": parts,
            "jobs": manifest.get("job_count", 0),
            "tasks": manifest.get("task_count", 0),
            "job_id": str(job_id),
            "remote_root": manifest.get("remote_root", ""),
            "local_bundle": str(bundle.absolute()),
            "order_file": "",
        }, path=path)
        done.append((name, job_id, manifest.get("task_count", 0)))

    return done


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("pairs", nargs="+", help="NAME=JOBID")
    args = parser.parse_args(argv)

    pairs = []
    for item in args.pairs:
        name, _, job_id = item.partition("=")
        pairs.append((name, job_id))

    for name, job_id, tasks in import_bundles(args.host, args.user, args.root, pairs):
        print(f"{name}: job {job_id}, {tasks} tasks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
