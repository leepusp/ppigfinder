from dataclasses import replace
import unittest
import shlex

from ppigfinder.integrations.af3.runner import (
    AF3RunnerConfig,
    build_hpc_af3_command,
)


class AF3HPCRunnerTests(unittest.TestCase):

    def setUp(self):
        self.config = AF3RunnerConfig(
            mode="official",
            python="/opt/af3/bin/python",
            script="/opt/alphafold3/run_alphafold.py",
            model_dir="/data/models",
            db_dir="/data/databases",
        )

        self.input = "/project/inputs/pair.json"
        self.output = "/project/results/pair"

    def build(self, **changes):
        return build_hpc_af3_command(
            replace(self.config, **changes),
            self.input,
            self.output,
        )

    def test_official_runner(self):
        argv = self.build()

        self.assertEqual(argv[0], "/opt/af3/bin/python")
        self.assertEqual(
            argv[1],
            "/opt/alphafold3/run_alphafold.py",
        )
        self.assertIn(
            "--json_path=/project/inputs/pair.json",
            argv,
        )
        self.assertIn(
            "--output_dir=/project/results/pair",
            argv,
        )

    def test_docker(self):
        argv = self.build(
            mode="docker",
            docker_image="alphafold3:validated",
            docker_gpu_request="device=GPU-example",
        )

        self.assertEqual(
            argv[:3], ["docker", "run", "--rm"]
        )

        self.assertIn(
            "--json_path=/ppig_input/pair.json",
            argv,
        )

        self.assertIn(
            "type=bind,src=/data/models,"
            "dst=/ppig_models,readonly",
            argv,
        )

    def test_apptainer(self):
        argv = self.build(
            mode="apptainer",
            apptainer_image="/containers/alphafold3.sif",
        )

        self.assertEqual(
            argv[:3], ["apptainer", "exec", "--nv"]
        )

        self.assertIn(
            "/data/models:/ppig_models:ro",
            argv,
        )

        self.assertIn(
            "/containers/alphafold3.sif",
            argv,
        )

    def test_singularity(self):
        argv = self.build(
            mode="apptainer",
            apptainer_command="singularity",
            apptainer_image="/containers/alphafold3.sif",
        )

        self.assertEqual(argv[0], "singularity")

    def test_no_scheduler_inside_runner(self):
        argv = self.build()

        self.assertNotIn("sbatch", argv)
        self.assertFalse(
            any(x.startswith("--slurm") for x in argv)
        )

    def test_wrapper_not_required(self):
        with self.assertRaises(ValueError):
            self.build(mode="wrapper")

    def test_missing_script_rejected(self):
        with self.assertRaises(ValueError):
            self.build(script="")

    def test_relative_remote_path_rejected(self):
        with self.assertRaises(ValueError):
            self.build(db_dir="databases")

    def test_docker_requires_explicit_gpu_access(self):
        with self.assertRaises(ValueError):
            self.build(
                mode="docker",
                docker_gpu_request="",
            )

        with self.assertRaises(ValueError):
            self.build(
                mode="docker",
                docker_gpu_request="all",
            )

    def test_protected_output(self):
        with self.assertRaises(ValueError):
            build_hpc_af3_command(
                self.config,
                self.input,
                "/data/models/results",
            )

    def test_shell_quoting_roundtrip(self):
        argv = build_hpc_af3_command(
            self.config,
            "/project/input files/pair.json",
            "/project/output files/pair",
        )

        self.assertEqual(
            shlex.split(shlex.join(argv)),
            argv,
        )

    def test_remote_paths_need_not_exist_locally(self):
        argv = self.build(
            model_dir="/remote_test/models",
            db_dir="/remote_test/databases",
        )

        self.assertIn(
            "--model_dir=/remote_test/models",
            argv,
        )


if __name__ == "__main__":
    unittest.main()
