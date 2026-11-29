from dataclasses import replace
from pathlib import Path

import json
import os
import subprocess
import sys
import tempfile
import unittest

from ppigfinder.integrations.af3.runner import (
    AF3RunnerConfig,
    build_hpc_af3_command,
)

from ppigfinder.structure_prediction.af3_slurm_bundle import (
    AF3SlurmConfig,
    write_af3_slurm_bundle,
)


def make_job(index):

    return {
        "name": f"bait_vs_orf_{index:05d}",
        "sequences": [
            {"proteinChain": {
                "sequence": "ACDEFGHIK",
                "count": 1,
            }},
            {"proteinChain": {
                "sequence": "LMNPQRSTVWY",
                "count": 1,
            }},
        ],
    }


class AF3SlurmBundleTests(unittest.TestCase):

    def setUp(self):

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

        self.root = Path(self.tmp.name)
        self.bundle = self.root / "experiment"

        self.remote_root = (
            "/home/testuser/experiment"
            if os.name == "nt"
            else str(self.bundle)
        )

        self.script = self.root / "run_alphafold.py"

        self.script.write_text(
            """
import argparse
import json
from pathlib import Path

p = argparse.ArgumentParser()
for key in (
    "json_path", "output_dir", "model_dir", "db_dir"
):
    p.add_argument("--" + key, required=True)

a = p.parse_args()

job = json.loads(
    Path(a.json_path).read_text()
)

assert job["dialect"] == "alphafold3"

if job["name"] == "fail_prediction":
    raise SystemExit(9)

Path(a.output_dir, "mock_result.json").write_text(
    json.dumps({"name": job["name"], "status": "PASS"})
)
""",
            encoding="utf-8",
        )

        self.runner = AF3RunnerConfig(
            mode="official",
            python=(
                "/usr/bin/python3"
                if os.name == "nt"
                else sys.executable
            ),
            script=(
                "/opt/af3/run_alphafold.py"
                if os.name == "nt"
                else str(self.script)
            ),
            model_dir=(
                "/data/models"
                if os.name == "nt"
                else str(self.root / "models")
            ),
            db_dir=(
                "/data/databases"
                if os.name == "nt"
                else str(self.root / "databases")
            ),
        )

        self.resources = AF3SlurmConfig(
            cpus=4,
            memory="16G",
            walltime="02:00:00",
            gres="gpu:1",
            partition="test_partition",
            account="test_account",
            qos="test_qos",
            jobs_per_task=2,
            max_concurrent=2,
        )

    def build(self, jobs=None, **changes):

        if jobs is None:
            jobs = [make_job(i) for i in range(5)]

        return write_af3_slurm_bundle(
            jobs,
            self.bundle,
            self.remote_root,
            self.runner,
            replace(self.resources, **changes),
        )

    def run_task(self, index):

        env = dict(os.environ)
        env["SLURM_ARRAY_TASK_ID"] = str(index)

        return subprocess.run(
            ["bash", str(self.bundle / "run_array.sh")],
            env=env,
            capture_output=True,
            text=True,
        )

    def test_resource_directives(self):

        result = self.build()

        self.assertEqual(result.job_count, 5)
        self.assertEqual(result.task_count, 3)

        script = (
            self.bundle / "run_array.sh"
        ).read_text()

        for directive in (
            "--array=1-3%2",
            "--partition=test_partition",
            "--account=test_account",
            "--qos=test_qos",
            "--gres=gpu:1",
            "--cpus-per-task=4",
            "--mem=16G",
        ):
            self.assertIn(directive, script)

    def test_no_institutional_defaults(self):

        self.build(
            partition="",
            account="",
            qos="",
        )

        script = (
            self.bundle / "run_array.sh"
        ).read_text()

        for key in (
            "--partition",
            "--account",
            "--qos",
        ):
            self.assertNotIn(key, script)

    def test_native_inputs_and_manifest(self):

        self.build()

        manifest = json.loads(
            (self.bundle / "manifest.json").read_text()
        )

        self.assertEqual(manifest["job_count"], 5)

        for item in manifest["jobs"]:

            payload = json.loads(
                (self.bundle / item["input"]).read_text()
            )

            self.assertIsInstance(payload, dict)
            self.assertEqual(payload["dialect"], "alphafold3")
            self.assertEqual(payload["modelSeeds"], [1])

    @unittest.skipUnless(
        os.name == "posix",
        "Requires native POSIX shell execution",
    )
    def test_shell_syntax_and_integrity(self):

        self.build()

        for script in self.bundle.rglob("*.sh"):
            subprocess.run(
                ["bash", "-n", str(script)],
                check=True,
            )

        subprocess.run(
            ["sha256sum", "-c", "SHA256SUMS"],
            cwd=self.bundle,
            check=True,
            capture_output=True,
        )

    @unittest.skipUnless(
        os.name == "posix",
        "Requires native POSIX shell execution",
    )
    def test_execute_mock_array(self):

        self.build()

        for index in (1, 2, 3):

            result = self.run_task(index)

            self.assertEqual(
                result.returncode,
                0,
                result.stderr,
            )

        self.assertEqual(
            len(list(
                (self.bundle / "results").rglob(
                    "mock_result.json"
                )
            )),
            5,
        )

    @unittest.skipUnless(
        os.name == "posix",
        "Requires native POSIX shell execution",
    )
    def test_failure_does_not_skip_remaining_jobs(self):

        failed = make_job(0)
        failed["name"] = "fail_prediction"

        self.build(jobs=[failed, make_job(1)])

        result = self.run_task(1)

        self.assertNotEqual(result.returncode, 0)

        self.assertIn(
            "AF3_JOB_FAIL=job_000001",
            result.stderr,
        )

        self.assertTrue(
            (
                self.bundle /
                "results/job_000002/mock_result.json"
            ).is_file()
        )

    @unittest.skipUnless(
        os.name == "posix",
        "Requires native POSIX shell execution",
    )
    def test_existing_outputs_not_overwritten(self):

        self.build(jobs=[make_job(0)])

        self.assertEqual(
            self.run_task(1).returncode,
            0,
        )

        self.assertNotEqual(
            self.run_task(1).returncode,
            0,
        )

    @unittest.skipUnless(
        os.name == "posix",
        "Requires native POSIX shell execution",
    )
    def test_submit_requires_explicit_action(self):

        self.build()

        result = subprocess.run(
            ["bash", str(self.bundle / "submit.sh")],
            capture_output=True,
            text=True,
        )

        self.assertEqual(result.returncode, 2)

    def test_invalid_partition_rejected(self):

        with self.assertRaises(ValueError):
            self.build(partition="queue\n#SBATCH --nodes=99")

        self.assertFalse(self.bundle.exists())

    def test_missing_gpu_request_rejected(self):

        with self.assertRaises(ValueError):
            self.build(gres="")

    def test_existing_bundle_rejected(self):

        self.build()

        with self.assertRaises(FileExistsError):
            self.build()

    def test_proteome_scale(self):

        result = self.build(
            jobs=[make_job(i) for i in range(4303)],
            jobs_per_task=50,
            max_concurrent=8,
        )

        self.assertEqual(result.job_count, 4303)
        self.assertEqual(result.task_count, 87)

        self.assertEqual(
            len(list(
                (self.bundle / "inputs").glob("*.json")
            )),
            4303,
        )

        self.assertEqual(
            len(list(
                (self.bundle / "tasks").glob("*.sh")
            )),
            87,
        )

    def test_external_file_reference_rejected(self):

        native = {
            "name": "external_msa",
            "modelSeeds": [1],
            "dialect": "alphafold3",
            "version": 3,
            "sequences": [
                {"protein": {
                    "id": "A",
                    "sequence": "ACDEFGHIK",
                    "unpairedMsaPath": "/external/msa.a3m",
                }}
            ],
        }

        with self.assertRaises(ValueError):
            self.build(jobs=[native])

    def test_control_characters_rejected(self):

        with self.assertRaises(ValueError):
            build_hpc_af3_command(
                self.runner,
                "/inputs/bad\nname.json",
                "/results/job",
            )

    def test_container_bundle(self):

        self.runner = replace(
            self.runner,
            mode="apptainer",
            apptainer_image="/containers/alphafold3.sif",
        )

        self.build(jobs=[make_job(0)])

        script = (
            self.bundle / "tasks/task_000001.sh"
        ).read_text()

        self.assertIn("apptainer exec --nv", script)

        self.assertIn(
            "--json_path=/ppig_input/job_000001.json",
            script,
        )

        self.assertNotIn("sbatch", script)


if __name__ == "__main__":
    unittest.main()
