#!/usr/bin/env python3
"""Offline checks for ppigFinder Zenodo software metadata; never publishes."""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys
import tomllib


def validate(root: Path, release_tag: str | None = None) -> None:
    errors: list[str] = []
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    cff = (root / "CITATION.cff").read_text(encoding="utf-8")
    zenodo = json.loads((root / ".zenodo.json").read_text(encoding="utf-8"))

    def field(key: str) -> str | None:
        m = re.search(r"^" + re.escape(key) + r":\s*(.+)\s*$", cff, re.MULTILINE)
        return m.group(1).strip().strip("\"'") if m else None

    version = str(project["version"])
    if field("version") != version:
        errors.append("CITATION.cff version does not match pyproject.toml")
    if field("repository-code") != "https://github.com/leepusp/ppigfinder":
        errors.append("CITATION.cff must reference the updated repository")
    if any(x != "MIT" for x in ((project["license"].get("text") if isinstance(project.get("license"), dict) else project.get("license")), field("license"), zenodo.get("license"))):
        errors.append("Software license is not consistently MIT")
    if zenodo.get("upload_type") != "software" or zenodo.get("access_right") != "open":
        errors.append("Expected an open-access software deposit")
    if not isinstance(zenodo.get("title"), str) or not zenodo["title"].startswith("ppigFinder"):
        errors.append("Zenodo title is missing or incorrect")

    pairs = re.findall(r'^  - given-names: "([^"]+)"\n    family-names: "([^"]+)"', cff, re.MULTILINE)
    expected = [last + ", " + first for first, last in pairs]
    creators = zenodo.get("creators")
    if not expected or not isinstance(creators, list) or not all(isinstance(c, dict) for c in creators):
        errors.append("Creators missing from the software metadata")
    elif [c.get("name") for c in creators] != expected:
        errors.append("Zenodo creators differ from CITATION.cff authors/order")

    rels = zenodo.get("related_identifiers", [])
    if not isinstance(rels, list) or not any(
        isinstance(rel, dict)
        and rel.get("scheme") == "doi"
        and rel.get("identifier") == "10.64898/2026.08.23.746524"
        and rel.get("relation") == "isDocumentedBy"
        for rel in rels
    ):
        errors.append("Preprint relation missing or incorrect")
    if "doi" in zenodo:
        errors.append("Do not pre-populate an unverified Zenodo DOI")

    if release_tag is not None:
        if release_tag != "v" + version:
            errors.append(f"Proposed release tag {release_tag!r} differs from package v{version}")
        released = field("date-released")
        if not released:
            errors.append("Set the actual date-released in CITATION.cff before creating the release")
        else:
            try:
                date.fromisoformat(released)
            except ValueError:
                errors.append("date-released must be a real ISO date")

    if errors:
        for err in errors:
            print("ZENODO_METADATA_ERROR: " + err, file=sys.stderr)
        raise SystemExit(1)
    print("ZENODO_METADATA=PASS")
    print("PACKAGE_VERSION=" + version)
    print("ZENODO_ARCHIVE=NOT_CREATED")
    print("ZENODO_RELEASE_GATE=" + ("METADATA_READY_FOR_REVIEW" if release_tag else "PREPARATION_ONLY"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--release-tag", default=None)
    args = parser.parse_args()
    validate(args.root.resolve(), args.release_tag)


if __name__ == "__main__":
    main()
