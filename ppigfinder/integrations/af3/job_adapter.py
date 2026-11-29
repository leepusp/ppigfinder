"""Convert existing protein jobs to native AlphaFold 3 inputs.

Independent of execution environment, scheduler and SSH.
No institutional commands or paths.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Iterable

from .schema import (
    prepare_native_job,
    validate_native_payload,
)


def _normalize_seeds(values):
    if not isinstance(values, (list, tuple)):
        raise ValueError("modelSeeds must be a sequence")

    seeds = []

    for value in values:
        if type(value) is int:
            seed = value
        elif isinstance(value, str) and value.isdecimal():
            seed = int(value)
        else:
            raise ValueError(f"Invalid model seed: {value!r}")

        if seed < 0:
            raise ValueError("Model seeds must be non-negative")

        seeds.append(seed)

    if not seeds:
        raise ValueError("At least one model seed is required")

    return seeds


def normalize_protein_job(
    job: dict,
    *,
    seeds=None,
    use_templates: bool | None = None,
) -> dict:
    """Normalize one native, Server or legacy protein job."""

    if not isinstance(job, dict):
        raise ValueError("Expected one AF3 job dictionary")

    dialect = job.get("dialect")

    if dialect == "alphafold3":
        payload = deepcopy(job)

        if seeds is not None:
            payload["modelSeeds"] = _normalize_seeds(seeds)

        validate_native_payload(payload)

        if use_templates is False:
            for entity in payload["sequences"]:
                protein = entity["protein"]
                protein.pop("templatesPath", None)
                protein["templates"] = []

        return validate_native_payload(payload)

    if dialect not in (None, "alphafoldserver"):
        raise ValueError(
            f"Unsupported AF3 dialect: {dialect!r}"
        )

    name = job.get("name")

    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing job name")

    entities = job.get("sequences")

    if not isinstance(entities, list) or not entities:
        raise ValueError(f"{name}: missing sequences")

    records = []
    annotations = []

    for index, entity in enumerate(entities, start=1):

        if (
            not isinstance(entity, dict)
            or set(entity) != {"proteinChain"}
        ):
            raise ValueError(
                f"{name}: unsupported entity #{index}; "
                "this adapter currently supports proteins only"
            )

        protein = entity["proteinChain"]

        if not isinstance(protein, dict):
            raise ValueError(f"{name}: invalid protein entity")

        unsupported = set(protein) - {
            "sequence",
            "count",
            "useStructureTemplate",
            "unpairedMsa",
        }

        if unsupported:
            raise ValueError(
                f"{name}: unsupported Server fields: "
                f"{sorted(unsupported)}"
            )

        sequence = protein.get("sequence")
        count = protein.get("count", 1)

        if not isinstance(sequence, str):
            raise ValueError(f"{name}: invalid protein sequence")

        if type(count) is not int or count < 1:
            raise ValueError(f"{name}: invalid chain count")

        if len(records) + count > 26:
            raise ValueError(
                f"{name}: more than 26 chains are not supported"
            )

        template_flag = protein.get("useStructureTemplate")

        if template_flag is not None and type(template_flag) is not bool:
            raise ValueError(f"{name}: invalid template flag")

        unpaired_msa = protein.get("unpairedMsa")

        if unpaired_msa is not None and not isinstance(
            unpaired_msa, str
        ):
            raise ValueError(f"{name}: invalid unpaired MSA")

        for copy_index in range(count):
            records.append(
                (f"entity_{index}_{copy_index + 1}", sequence)
            )

            annotations.append({
                "template_flag": template_flag,
                "unpaired_msa": unpaired_msa,
            })

    source_seeds = (
        seeds if seeds is not None
        else job.get("modelSeeds") or [1]
    )

    payload = prepare_native_job(
        records,
        name,
        _normalize_seeds(source_seeds),
    )

    for entity, annotation in zip(
        payload["sequences"], annotations
    ):
        protein = entity["protein"]

        disable_templates = (
            use_templates is False
            or (
                use_templates is None
                and annotation["template_flag"] is False
            )
        )

        if disable_templates:
            protein["templates"] = []

        if annotation["unpaired_msa"] is not None:
            protein["unpairedMsa"] = annotation["unpaired_msa"]

    return validate_native_payload(payload)


def normalize_protein_jobs(
    jobs: Iterable[dict],
    *,
    seeds=None,
    use_templates: bool | None = None,
) -> list[dict]:
    """Normalize a batch without modifying source jobs."""

    result = []
    names = set()

    for job in jobs:
        payload = normalize_protein_job(
            job,
            seeds=seeds,
            use_templates=use_templates,
        )

        name = payload["name"].casefold()

        if name in names:
            raise ValueError(
                f"Duplicate normalized job name: {name}"
            )

        names.add(name)
        result.append(payload)

    if not result:
        raise ValueError("No AF3 jobs supplied")

    return result
