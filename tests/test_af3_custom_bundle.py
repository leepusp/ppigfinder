import json
import subprocess
import os
import tempfile
import unittest
from pathlib import Path

from ppigfinder.integrations.af3.runner import AF3RunnerConfig

from ppigfinder.structure_prediction.af3_slurm_bundle import (
    AF3SlurmConfig,
    write_af3_slurm_bundle,
)


def native_job(name):

    return {
        "name": name,
        "modelSeeds": [1],
        "sequences": [
            {
                "protein": {
                    "id": "A",
                    "sequence": "MKTAYIAKQRQISFVK",
                }
            },
            {
                "protein": {
                    "id": "B",
                    "sequence": "MKWVTFISLLFLFSS",
                }
            },
        ],
        "dialect": "alphafold3",
        "version": 1,
    }


class CustomBundleTests(unittest.TestCase):

    def resources(self):

        return AF3SlurmConfig(
            cpus=2,
            memory="8G",
            walltime="00:10:00",
            gres="gpu:1",
            jobs_per_task=2,
            max_concurrent=1,
        )

    @unittest.skipUnless(
        os.name == "posix",
        "Requires native POSIX shell execution",
    )
    def test_custom_wrapper_execution(self):

        with tempfile.TemporaryDirectory() as temp:

            base = Path(temp)

            executable = base / "af3"

            executable.write_text(
                '''#!/usr/bin/env python3
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()

parser.add_argument("--json-path", required=True)
parser.add_argument("--job-name", required=True)
parser.add_argument("--workdir", required=True)
parser.add_argument("--stage", required=True)
parser.add_argument("--executor", required=True)

args = parser.parse_args()

payload = json.loads(
    Path(args.json_path).read_text()
)

assert payload["name"] == args.job_name
assert args.stage == "all"
assert args.executor == "local"

output = Path(args.workdir)
output.mkdir(parents=True, exist_ok=True)

(output / "execution_record.json").write_text(
    json.dumps({
        "job_name": args.job_name,
        "json_path": args.json_path,
        "output_dir": args.workdir,
    })
)
''',
                encoding="utf-8",
            )

            executable.chmod(0o700)

            runner = AF3RunnerConfig(
                mode="custom",
                custom_command=(
                    f"{executable} "
                    "--json-path {json_path} "
                    "--job-name {job_name} "
                    "--workdir {output_dir} "
                    "--stage all --executor local"
                ),
            )

            root = base / "experiment"

            bundle = write_af3_slurm_bundle(
                [
                    native_job("protein_A_B"),
                    native_job("protein_A_C"),
                ],
                root,
                str(root),
                runner,
                self.resources(),
            )

            self.assertEqual(bundle.job_count, 2)
            self.assertEqual(bundle.task_count, 1)

            manifest = json.loads(
                (root / "manifest.json").read_text()
            )

            self.assertEqual(
                manifest["backend"], "custom"
            )

            result = subprocess.run(
                [
                    "bash",
                    str(root / "tasks/task_000001.sh"),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )

            self.assertEqual(
                result.returncode,
                0,
                result.stdout + result.stderr,
            )

            for job in manifest["jobs"]:

                record_path = (
                    root
                    / job["output"]
                    / "execution_record.json"
                )

                self.assertTrue(
                    record_path.is_file(),
                    str(record_path),
                )

                record = json.loads(
                    record_path.read_text()
                )

                self.assertEqual(
                    record["job_name"],
                    job["name"],
                )

    def test_official_syntax_bundle(self):

        with tempfile.TemporaryDirectory() as temp:

            root = Path(temp) / "experiment"

            runner = AF3RunnerConfig(
                mode="custom",
                custom_command="af3",
                model_dir="/data/models",
                db_dir="/data/databases",
            )

            bundle = write_af3_slurm_bundle(
                [native_job("protein_A_B")],
                root,
                "/home/testuser/experiment",
                runner,
                self.resources(),
            )

            self.assertEqual(bundle.job_count, 1)

            script = (
                root / "tasks/task_000001.sh"
            ).read_text()

            self.assertIn(
                "--json_path=", script
            )

            self.assertIn(
                "--model_dir=/data/models", script
            )

            self.assertIn(
                "--db_dir=/data/databases", script
            )

            self.assertIn(
                "--output_dir=", script
            )


if __name__ == "__main__":
    unittest.main()
