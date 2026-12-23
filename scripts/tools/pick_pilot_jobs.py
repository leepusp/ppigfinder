"""Pick a small pilot set of the smallest predictions from AF3 bundles.

Reads inputs/job_*.json of every bundle folder under --root, keeps the ones
with at most --max-tokens residues (all chains counted; default no limit)
and writes COUNT of the smallest ones, spread evenly over that size range, to one JSON file that
"Load JSON file(s) from disk" in the Submit jobs tab can open.
Nothing is sent anywhere.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ppigfinder.integrations.remote.af3_slurm_classes import job_tokens


def read_jobs(root):
    jobs = []

    for path in sorted(Path(root).glob("*/inputs/job_*.json")):
        try:
            jobs.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue

    return jobs


def pick(jobs, count, max_tokens):
    small = sorted(
        (j for j in jobs if max_tokens is None or job_tokens(j) <= max_tokens),
        key=lambda j: (job_tokens(j), j.get("name", "")),
    )

    if len(small) <= count:
        return small

    step = (len(small) - 1) / (count - 1) if count > 1 else 0
    return [small[round(i * step)] for i in range(count)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--max-tokens", type=int, default=None,
                        help="optional upper limit; default: no limit")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    if args.count < 1:
        parser.error("--count must be at least 1")

    jobs = read_jobs(args.root)
    chosen = pick(jobs, args.count, args.max_tokens)

    if not chosen:
        print(f"No prediction found ({len(jobs)} read, limit {args.max_tokens}).")
        return 1

    Path(args.out).write_text(json.dumps(chosen, indent=1), encoding="utf-8")
    sizes = [job_tokens(j) for j in chosen]
    print(f"{len(jobs)} predictions read; {len(chosen)} written to {args.out} "
          f"({min(sizes)} to {max(sizes)} tokens)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
