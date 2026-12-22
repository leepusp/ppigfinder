from pathlib import Path
from unittest.mock import Mock
import tempfile
import unittest

from ppigfinder.integrations.af3.runner import AF3RunnerConfig
from ppigfinder.integrations.remote.af3_slurm_split import (
    merge_status,
    parse_job_ids,
    part_name,
    split_jobs,
    submit_in_parts,
    task_count,
)
from ppigfinder.structure_prediction.af3_slurm_bundle import (
    AF3SlurmConfig,
)


def make_jobs(n):
    return [{
        "name": f"pair_{i}",
        "sequences": [
            {"proteinChain": {"sequence": "ACDEFG", "count": 1}},
            {"proteinChain": {"sequence": "HIKLMN", "count": 1}},
        ],
    } for i in range(n)]


class SplitTests(unittest.TestCase):

    def test_interactome_needs_five_parts_with_one_job_per_task(self):

        parts = split_jobs(list(range(4302)), 1, 1000)

        self.assertEqual([len(p) for p in parts], [1000] * 4 + [302])
        self.assertEqual(sum(parts, []), list(range(4302)))

    def test_batching_avoids_splitting(self):

        parts = split_jobs(list(range(4302)), 5, 1000)

        self.assertEqual(len(parts), 1)
        self.assertEqual(task_count(4302, 5), 861)

    def test_part_names(self):

        self.assertEqual(part_name("exp", 1, 1), "exp")
        self.assertEqual(part_name("exp", 2, 5), "exp_part02")

    def test_job_id_parsing(self):

        self.assertEqual(parse_job_ids("10, 11 12"), ["10", "11", "12"])

        for bad in ("", "abc", "0", "12;rm", "10,x"):
            with self.assertRaises(ValueError):
                parse_job_ids(bad)

    def test_merge_status(self):

        merged = merge_status([
            {"job_id": "1", "queue": [{"job_id": "1_1"}],
             "accounting": [], "accounting_available": True},
            {"job_id": "2", "queue": [],
             "accounting": [{"job_id": "2_1"}],
             "accounting_available": False,
             "accounting_error": "denied"},
        ])

        self.assertEqual(merged["job_id"], "1,2")
        self.assertEqual(len(merged["queue"]), 1)
        self.assertEqual(len(merged["accounting"]), 1)
        self.assertFalse(merged["accounting_available"])
        self.assertEqual(merged["accounting_error"], "denied")


class SubmitInPartsTests(unittest.TestCase):

    def setUp(self):

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

        self.runner = AF3RunnerConfig(
            mode="official", python="/opt/python",
            script="/opt/run_alphafold.py",
            model_dir="/data/models", db_dir="/data/db",
        )
        self.resources = AF3SlurmConfig(
            cpus=4, memory="16G", walltime="02:00:00", gres="gpu:1",
        )

        self.controller = Mock()
        self.controller.bundle_path.side_effect = (
            lambda name: f"/remote/project/{name}"
        )
        self.controller.submit.side_effect = ["1001", "1002", "1003"]

    def run_parts(self, **kwargs):

        parts = split_jobs(make_jobs(7), 1, 3)

        return submit_in_parts(
            self.controller, parts, "exp", self.runner, self.resources,
            workdir=self.work, **kwargs,
        )

    def test_each_part_is_uploaded_and_submitted_once(self):

        messages = []
        records = self.run_parts(report=messages.append)

        self.assertEqual(
            [r["experiment"] for r in records],
            ["exp_part01", "exp_part02", "exp_part03"],
        )
        self.assertEqual([r["jobs"] for r in records], [3, 3, 1])
        self.assertEqual(
            [r["job_id"] for r in records], ["1001", "1002", "1003"]
        )
        self.assertEqual(self.controller.upload_bundle.call_count, 3)
        self.assertEqual(self.controller.submit.call_count, 3)
        self.assertTrue(any("PART 3/3" in m for m in messages))

    def test_on_record_receives_every_part_and_cannot_break_the_run(self):

        seen = []

        def hook(record):
            seen.append(record)
            raise OSError("disk full")

        messages = []
        records = self.run_parts(on_record=hook, report=messages.append)

        self.assertEqual(len(records), 3)
        self.assertEqual([r["part"] for r in seen], [1, 2, 3])
        self.assertEqual({r["group"] for r in seen}, {"exp"})
        self.assertTrue(all(r["local_bundle"] and r["remote_root"] for r in seen))
        self.assertTrue(any("HISTORY_NOT_SAVED" in m for m in messages))

    def test_upload_only_submits_nothing(self):

        records = self.run_parts(submit=False)

        self.assertEqual(self.controller.upload_bundle.call_count, 3)
        self.controller.submit.assert_not_called()
        self.assertTrue(all(r["job_id"] is None for r in records))

    def test_failure_names_finished_parts_and_stops(self):

        self.controller.submit.side_effect = [
            "1001", RuntimeError("sbatch refused"),
        ]

        with self.assertRaises(RuntimeError) as caught:
            self.run_parts()

        text = str(caught.exception)

        self.assertIn("Part 2 of 3", text)
        self.assertIn("exp_part01 (job 1001)", text)
        self.assertEqual(self.controller.upload_bundle.call_count, 2)


if __name__ == "__main__":
    unittest.main()
