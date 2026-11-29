import copy
import unittest

from ppigfinder.integrations.af3.job_adapter import (
    normalize_protein_job,
    normalize_protein_jobs,
)

from ppigfinder.integrations.af3.schema import (
    validate_native_payload,
)


def protein_job(name="test_pair", count=1):
    return {
        "name": name,
        "sequences": [
            {
                "proteinChain": {
                    "sequence": "ACDEFGHIK",
                    "count": count,
                }
            },
            {
                "proteinChain": {
                    "sequence": "LMNPQRSTVWY",
                    "count": 1,
                }
            },
        ],
    }


class AF3JobAdapterTests(unittest.TestCase):

    def test_legacy_pair(self):
        source = protein_job()
        before = copy.deepcopy(source)

        result = normalize_protein_job(source)

        self.assertEqual(result["dialect"], "alphafold3")
        self.assertEqual(result["modelSeeds"], [1])

        self.assertEqual(
            [x["protein"]["id"] for x in result["sequences"]],
            ["A", "B"],
        )

        self.assertEqual(source, before)

    def test_chain_stoichiometry(self):
        result = normalize_protein_job(
            protein_job(count=3)
        )

        self.assertEqual(len(result["sequences"]), 4)

        self.assertEqual(
            [x["protein"]["id"] for x in result["sequences"]],
            ["A", "B", "C", "D"],
        )

    def test_homodimer(self):
        job = protein_job(count=2)
        job["sequences"] = job["sequences"][:1]

        result = normalize_protein_job(job)

        self.assertEqual(len(result["sequences"]), 2)
        self.assertEqual(
            result["sequences"][0]["protein"]["sequence"],
            result["sequences"][1]["protein"]["sequence"],
        )

    def test_server_seeds(self):
        job = protein_job()
        job["dialect"] = "alphafoldserver"
        job["modelSeeds"] = ["17", "42"]

        result = normalize_protein_job(job)

        self.assertEqual(result["modelSeeds"], [17, 42])

    def test_disable_templates(self):
        result = normalize_protein_job(
            protein_job(),
            use_templates=False,
        )

        for entity in result["sequences"]:
            self.assertEqual(
                entity["protein"]["templates"], []
            )

    def test_native_roundtrip(self):
        original = normalize_protein_job(protein_job())
        result = normalize_protein_job(original)

        self.assertEqual(result, original)
        self.assertIsNot(result, original)

    def test_unsupported_entity_rejected(self):
        job = protein_job()
        job["sequences"].append({
            "dnaSequence": {
                "sequence": "ACGT",
                "count": 1,
            }
        })

        with self.assertRaises(ValueError):
            normalize_protein_job(job)

    def test_unknown_fields_rejected(self):
        job = protein_job()
        job["sequences"][0]["proteinChain"][
            "maxTemplateDate"
        ] = "2020-01-01"

        with self.assertRaises(ValueError):
            normalize_protein_job(job)

    def test_duplicate_names_rejected(self):
        with self.assertRaises(ValueError):
            normalize_protein_jobs([
                protein_job("A B"),
                protein_job("A_B"),
            ])

    def test_invalid_seed_rejected(self):
        with self.assertRaises(ValueError):
            normalize_protein_job(
                protein_job(), seeds=[-1]
            )

    def test_proteome_scale(self):
        jobs = [
            protein_job(f"bait_vs_orf_{index:05d}")
            for index in range(4303)
        ]

        result = normalize_protein_jobs(jobs)

        self.assertEqual(len(result), 4303)

        for job in result:
            validate_native_payload(job)

        self.assertEqual(
            len({job["name"] for job in result}),
            4303,
        )


if __name__ == "__main__":
    unittest.main()
