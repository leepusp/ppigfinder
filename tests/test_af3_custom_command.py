import shlex
import unittest

from ppigfinder.integrations.af3.runner import (
    AF3RunnerConfig,
    build_hpc_af3_command,
)


class CustomAF3CommandTests(unittest.TestCase):

    def render(
        self,
        command,
        *,
        models="",
        databases="",
        name="protein_A_B",
        output="/work/results/job_000001",
    ):

        config = AF3RunnerConfig(
            mode="custom",
            custom_command=command,
            model_dir=models,
            db_dir=databases,
        )

        return build_hpc_af3_command(
            config,
            "/work/inputs/job_000001.json",
            output,
            job_name=name,
        )

    def test_executable_only(self):

        argv = self.render(
            "af3",
            models="/data/models",
            databases="/data/databases",
        )

        self.assertEqual(argv, [
            "af3",
            "--json_path=/work/inputs/job_000001.json",
            "--model_dir=/data/models",
            "--db_dir=/data/databases",
            "--output_dir=/work/results/job_000001",
        ])

    def test_custom_wrapper(self):

        argv = self.render(
            "af3 --json-path {json_path} "
            "--job-name {job_name} "
            "--workdir {output_dir} "
            "--stage all --executor local"
        )

        self.assertEqual(argv, [
            "af3",
            "--json-path",
            "/work/inputs/job_000001.json",
            "--job-name",
            "protein_A_B",
            "--workdir",
            "/work/results/job_000001",
            "--stage",
            "all",
            "--executor",
            "local",
        ])

    def test_absolute_executable(self):

        argv = self.render(
            "/opt/bin/af3",
            models="/data/models",
            databases="/data/databases",
        )

        self.assertEqual(argv[0], "/opt/bin/af3")

    def test_optional_models_and_databases(self):

        argv = self.render(
            "af3 --input {json_path} "
            "--output {output_dir}"
        )

        self.assertEqual(len(argv), 5)

    def test_shell_quoting(self):

        argv = self.render(
            "af3 --input {json_path} "
            "--output {output_dir} "
            '--label "{job_name}"',
            name="protein A B",
        )

        self.assertEqual(
            shlex.split(shlex.join(argv)), argv
        )

        self.assertEqual(argv[-1], "protein A B")

    def test_unknown_placeholder(self):

        with self.assertRaises(ValueError):
            self.render(
                "af3 {json_path} {output_dir} {unknown}"
            )

    def test_required_placeholders(self):

        with self.assertRaises(ValueError):
            self.render("af3 {json_path}")

    def test_missing_models(self):

        with self.assertRaises(ValueError):
            self.render("af3")

    def test_missing_job_name(self):

        with self.assertRaises(ValueError):
            self.render(
                "af3 {json_path} "
                "{output_dir} {job_name}",
                name=None,
            )

    def test_reject_scheduler_command(self):

        with self.assertRaises(ValueError):
            self.render(
                "sbatch {json_path} {output_dir}"
            )

    def test_reject_shell_expressions(self):

        with self.assertRaises(ValueError):
            self.render(
                "af3 {json_path} {output_dir} "
                "&& echo done"
            )

    def test_reject_invalid_format(self):

        with self.assertRaises(ValueError):
            self.render(
                "af3 {json_path!r} {output_dir}"
            )

    def test_protected_directories(self):

        with self.assertRaises(ValueError):
            self.render(
                "af3",
                models="/data/models",
                databases="/data/databases",
                output="/data/models/results",
            )

    def test_relative_output_rejected(self):

        with self.assertRaises(ValueError):
            self.render(
                "af3 {json_path} {output_dir}",
                output="relative/results",
            )

    def test_no_institutional_defaults(self):

        config = AF3RunnerConfig()

        self.assertEqual(
            config.custom_command, ""
        )


if __name__ == "__main__":
    unittest.main()
