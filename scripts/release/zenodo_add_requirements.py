#!/usr/bin/env python3
"""Add an "AlphaFold 3 requirements" section to the description of a
published Zenodo record, without creating a new version or a new DOI.

Only the description is changed; every other metadata field is sent back
exactly as Zenodo returned it. Default is a dry run (nothing is changed).

  export ZENODO_TOKEN=...            # your token; never paste it in chat
  python zenodo_add_requirements.py RECORD_ID            # dry run
  python zenodo_add_requirements.py RECORD_ID --apply    # edit + publish

RECORD_ID is the number at the end of the record URL
(https://zenodo.org/records/NUMBER). Use the number of the v2.10.0 version.
Token scopes needed: deposit:write and deposit:actions.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime

BASE = "https://zenodo.org/api"
MARK = "<!-- ppigfinder-requirements -->"

SECTION = MARK + """
<h3>Requirements</h3>
<p>The genome analysis and candidate-selection steps of ppigfinder (ORF prediction,
BLAST+/HMMER annotation, neighborhood analysis, job design, result import and ranking)
run on a regular computer (Windows, Linux or macOS, Python 3.11+), CPU only.
Structure prediction of the protein pairs requires <b>AlphaFold 3 and a GPU</b>; it is the only
step that does. ppigfinder prepares the inputs and submits them to an AlphaFold 3 installation,
usually on a GPU cluster through Slurm. AlphaFold 3 is external: it is installed by the user or
the HPC administrators, who also obtain its model parameters and databases.</p>
<p>AlphaFold 3 requirements, as set by Google DeepMind (checked 22 December 2026 against the
official installation and performance notes; verify them for your version):
Linux (Ubuntu 22.04 LTS tested); NVIDIA GPU with compute capability 8.0 or higher
(80 GB verified on A100 and H100; inputs up to 5,120 tokens fit on one 80 GB GPU);
at least 64 GB RAM recommended; up to 1 TB disk (databases about 252 GB download,
about 630 GB unpacked; SSD recommended); rootless Docker and CUDA 12.6 on the host.</p>
<p>Current README with the full requirements table:
<a href="https://github.com/leepusp/ppigfinder#requirements">https://github.com/leepusp/ppigfinder#requirements</a></p>
"""


def call(method, path, token, body=None):
    request = urllib.request.Request(
        BASE + path,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        sys.exit(f"HTTP {exc.code} on {method} {path}: {exc.read()[:500]!r}")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv

    if len(args) != 1 or not args[0].isdigit():
        sys.exit(__doc__)

    token = os.environ.get("ZENODO_TOKEN", "")
    if not token:
        sys.exit("Set ZENODO_TOKEN in this shell first (do not paste it in chat).")

    record = args[0]
    current = call("GET", f"/deposit/depositions/{record}", token)
    print("title    :", current.get("title"))
    print("state    :", current.get("state"), " submitted:", current.get("submitted"))
    print("doi      :", current.get("doi"))

    metadata = current.get("metadata", {})
    description = metadata.get("description", "")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = f"zenodo_{record}_metadata_backup_{stamp}.json"
    with open(backup, "w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2, ensure_ascii=False)
    print("backup of the current metadata:", backup)

    if MARK in description:
        sys.exit("The requirements section is already in the description. Nothing to do.")

    metadata["description"] = description + "\n" + SECTION

    if not apply:
        print("\nDRY RUN. The description would get this section appended:\n")
        print(SECTION)
        print("Run again with --apply to edit and publish (the DOI does not change).")
        return

    # Open the published record for editing, send back the same metadata with the
    # longer description, publish. Edits of metadata do not create a new DOI.
    call("POST", f"/deposit/depositions/{record}/actions/edit", token)
    call("PUT", f"/deposit/depositions/{record}", token, {"metadata": metadata})
    done = call("POST", f"/deposit/depositions/{record}/actions/publish", token)
    print("published again. DOI unchanged:", done.get("doi"))
    print("check:", done.get("links", {}).get("html", ""))


main()
