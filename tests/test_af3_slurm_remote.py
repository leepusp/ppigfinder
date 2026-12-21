from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, MagicMock

import json
import subprocess
import tempfile
import unittest

from ppigfinder.integrations.af3.runner import (
    AF3RunnerConfig,
)

from ppigfinder.structure_prediction.af3_slurm_bundle import (
    AF3SlurmConfig,
    write_af3_slurm_bundle,
)

from ppigfinder.integrations.remote.af3_slurm_remote import (
    RemoteAF3Slurm,
    _read_bundle,
)

from ppigfinder.integrations.remote.transport import (
    RemoteConnectionError,
)


class RemoteAF3SlurmTests(unittest.TestCase):

    def setUp(self):

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)

        self.root = Path(tmp.name)
        self.local = self.root / "bundle"

        self.transport = Mock()
        self.transport.remote_root = "/remote/project"
        self.sftp = MagicMock()
        self.transport._sftp_required.return_value = self.sftp

        self.run = Mock()

        self.controller = RemoteAF3Slurm(
            self.transport,
            run=self.run,
        )

        jobs = [{
            "name": "pair_1",
            "sequences": [
                {"proteinChain": {
                    "sequence": "ACDEFG",
                    "count": 1,
                }},
                {"proteinChain": {
                    "sequence": "HIKLMN",
                    "count": 1,
                }},
            ],
        }]

        write_af3_slurm_bundle(
            jobs,
            self.local,
            "/remote/project/experiment",
            AF3RunnerConfig(
                mode="official",
                python="/opt/python",
                script="/opt/run_alphafold.py",
                model_dir="/data/models",
                db_dir="/data/db",
            ),
            AF3SlurmConfig(
                cpus=4,
                memory="16G",
                walltime="02:00:00",
                gres="gpu:1",
            ),
        )

    def result(self, stdout="", stderr="", code=0):

        return subprocess.CompletedProcess(
            [],
            code,
            stdout,
            stderr,
        )

    def test_local_bundle_integrity(self):

        manifest, files = _read_bundle(self.local)

        self.assertEqual(manifest["job_count"], 1)
        self.assertIn("SHA256SUMS", files)

    def test_modified_input_rejected(self):

        path = self.local / "inputs/job_000001.json"

        path.write_text("{}")

        with self.assertRaises(ValueError):
            _read_bundle(self.local)

    def test_untracked_file_rejected(self):

        (self.local / "extra.txt").write_text("extra")

        with self.assertRaises(ValueError):
            _read_bundle(self.local)

    def test_unsafe_remote_name(self):

        for name in (
            "../experiment",
            "/experiment",
            "other/experiment",
        ):

            with self.assertRaises(ValueError):
                self.controller.bundle_path(name)

    def test_remote_path_mismatch_rejected(self):

        with self.assertRaises(ValueError):
            self.controller.upload_bundle(
                self.local,
                "different",
            )

        self.sftp.put.assert_not_called()

    def test_upload_preserves_filenames(self):

        self.controller.verify = Mock()

        receipt = self.controller.upload_bundle(
            self.local,
            "experiment",
        )

        self.assertEqual(receipt.job_count, 1)

        paths = [
            call.args[1]
            for call in self.sftp.put.call_args_list
        ]

        self.assertIn(
            "/remote/project/experiment/inputs/job_000001.json",
            paths,
        )

        self.assertIn(
            "/remote/project/experiment/run_array.sh",
            paths,
        )

        self.controller.verify.assert_called_once()

    def test_large_bundle_uploads_as_one_archive(self):

        import shutil
        import tarfile

        big = self.root / "big"

        jobs = [{
            "name": f"pair_{i}",
            "sequences": [
                {"proteinChain": {"sequence": "ACDEFG", "count": 1}},
                {"proteinChain": {"sequence": "HIKLMN", "count": 1}},
            ],
        } for i in range(250)]

        write_af3_slurm_bundle(
            jobs,
            big,
            "/remote/project/bigexp",
            AF3RunnerConfig(
                mode="official",
                python="/opt/python",
                script="/opt/run_alphafold.py",
                model_dir="/data/models",
                db_dir="/data/db",
            ),
            AF3SlurmConfig(
                cpus=4, memory="16G", walltime="02:00:00",
                gres="gpu:1", jobs_per_task=5,
            ),
        )

        self.controller.verify = Mock()
        sent = {}

        def fake_put(source, destination, confirm=True):
            copy = self.root / "received.tar.gz"
            shutil.copy(source, copy)
            sent["destination"] = destination

        self.sftp.put.side_effect = fake_put
        self.run.return_value = self.result()

        receipt = self.controller.upload_bundle(big, "bigexp")

        self.assertEqual(self.sftp.put.call_count, 1)
        self.assertEqual(
            sent["destination"],
            "/remote/project/bigexp/.ppigfinder_bundle_upload.tar.gz",
        )
        self.assertEqual(receipt.job_count, 250)

        argv = self.run.call_args.args[0]
        self.assertEqual(argv[:2], ["tar", "-xzf"])
        self.assertIn("--no-same-owner", argv)

        self.sftp.remove.assert_called_once_with(sent["destination"])
        self.controller.verify.assert_called_once()

        _, files = _read_bundle(big)

        with tarfile.open(self.root / "received.tar.gz") as tar:
            names = tar.getnames()

        self.assertEqual(sorted(names), sorted(files))

        for name in names:
            self.assertFalse(name.startswith("/") or ".." in name)

    def test_small_bundle_keeps_per_file_upload(self):

        self.controller.verify = Mock()
        self.controller.upload_bundle(self.local, "experiment")

        self.assertGreater(self.sftp.put.call_count, 1)
        self.sftp.remove.assert_not_called()

    def test_existing_remote_bundle_rejected(self):

        self.sftp.mkdir.side_effect = FileExistsError()

        with self.assertRaises(FileExistsError):

            self.controller.upload_bundle(
                self.local,
                "experiment",
            )

        self.sftp.put.assert_not_called()

    def test_resource_discovery(self):

        self.run.return_value = self.result(
            "compute*|up|1-00:00:00|idle|2|64|256000|gpu:2\n"
        )

        rows = self.controller.resources()

        self.assertEqual(rows[0].partition, "compute")
        self.assertTrue(rows[0].is_default)

    def test_submission_requires_confirmation(self):

        with self.assertRaises(ValueError):
            self.controller.submit(None)

        self.run.assert_not_called()

    def test_explicit_submission(self):

        self.controller.validate = Mock()

        self.run.return_value = self.result(
            "manifest.json: OK\n12345;cluster\n"
        )

        receipt = SimpleNamespace(
            remote_root="/remote/project/experiment"
        )

        job_id = self.controller.submit(
            receipt,
            confirm=True,
        )

        self.assertEqual(job_id, "12345")

        self.sftp.open.assert_called_once_with(
            "/remote/project/experiment/"
            ".submission_attempt/job_id.txt",
            "w",
        )

        stream = self.sftp.open.return_value.__enter__.return_value

        stream.write.assert_called_once_with("12345\n")


        self.sftp.mkdir.assert_called_once_with(
            "/remote/project/experiment/.submission_attempt",
            mode=0o700,
        )

    def test_duplicate_submission_rejected(self):

        self.controller.validate = Mock()

        self.sftp.mkdir.side_effect = FileExistsError()

        receipt = SimpleNamespace(
            remote_root="/remote/project/experiment"
        )

        with self.assertRaises(RemoteConnectionError):

            self.controller.submit(
                receipt,
                confirm=True,
            )

        self.run.assert_not_called()

    def test_array_status(self):

        self.run.side_effect = [
            self.result(
                "12345_2|RUNNING|node01\n"
                "12345_3|PENDING|Resources\n"
            ),
            self.result(
                "12345_1|COMPLETED|0:0\n"
            ),
        ]

        status = self.controller.array_status("12345")

        self.assertEqual(len(status["queue"]), 2)

        self.assertEqual(
            status["accounting"][0]["state"],
            "COMPLETED",
        )

    def test_accounting_unavailable_is_reported(self):

        self.run.side_effect = [
            self.result("12345_1|RUNNING|node01\n"),
            self.result(stderr="Unavailable", code=1),
        ]

        status = self.controller.array_status("12345")

        self.assertFalse(
            status["accounting_available"]
        )

    def test_cancel_requires_confirmation(self):

        with self.assertRaises(ValueError):
            self.controller.cancel("12345")

        self.run.assert_not_called()

    def test_explicit_cancel(self):

        self.run.return_value = self.result()

        self.controller.cancel(
            "12345",
            confirm=True,
        )

        self.run.assert_called_once_with(
            ["scancel", "12345"],
            timeout=60,
        )



    def test_recover_submitted_bundle(self):

        import stat

        self.controller.verify = Mock()

        self.sftp.lstat.side_effect = [
            SimpleNamespace(st_mode=stat.S_IFDIR),
            SimpleNamespace(st_mode=stat.S_IFREG),
        ]

        stream = self.sftp.open.return_value.__enter__.return_value
        stream.read.return_value = b"12345\n"

        receipt, job_id, attempted = (
            self.controller.recover_bundle(self.local)
        )

        self.assertEqual(receipt.job_count, 1)
        self.assertEqual(job_id, "12345")
        self.assertTrue(attempted)

        self.run.assert_not_called()

    def test_recover_without_submission(self):

        import errno

        self.controller.verify = Mock()

        self.sftp.lstat.side_effect = FileNotFoundError(
            errno.ENOENT, "not found"
        )

        receipt, job_id, attempted = (
            self.controller.recover_bundle(self.local)
        )

        self.assertEqual(receipt.job_count, 1)
        self.assertIsNone(job_id)
        self.assertFalse(attempted)

    def test_recover_uncertain_submission(self):

        import errno
        import stat

        self.controller.verify = Mock()

        self.sftp.lstat.side_effect = [
            SimpleNamespace(st_mode=stat.S_IFDIR),
            FileNotFoundError(errno.ENOENT, "not found"),
        ]

        receipt, job_id, attempted = (
            self.controller.recover_bundle(self.local)
        )

        self.assertIsNone(job_id)
        self.assertTrue(attempted)

    def test_download_results_and_logs(self):

        import stat

        self.controller.verify = Mock()

        self.sftp.lstat.return_value = SimpleNamespace(
            st_mode=stat.S_IFDIR
        )

        self.sftp.listdir_attr.side_effect = [
            [
                SimpleNamespace(
                    filename="prediction",
                    st_mode=stat.S_IFDIR,
                )
            ],
            [
                SimpleNamespace(
                    filename="result.cif",
                    st_mode=stat.S_IFREG,
                )
            ],
            [
                SimpleNamespace(
                    filename="12345_1.out",
                    st_mode=stat.S_IFREG,
                )
            ],
        ]

        def download(remote, local):
            Path(local).write_text(remote)

        self.transport.download_file.side_effect = download

        receipt = SimpleNamespace(
            remote_root="/remote/project/experiment"
        )

        target = self.root / "download"

        result = self.controller.download_results(
            receipt, target
        )

        self.assertEqual(result["result_files"], 1)
        self.assertEqual(result["log_files"], 1)

        self.assertTrue(
            (target / "results/prediction/result.cif").is_file()
        )

        self.assertTrue(
            (target / "logs/12345_1.out").is_file()
        )

        self.assertTrue(
            (target / "manifest.json").is_file()
        )

    def test_download_rejects_symlink(self):

        import stat

        self.controller.verify = Mock()

        self.sftp.lstat.return_value = SimpleNamespace(
            st_mode=stat.S_IFDIR
        )

        self.sftp.listdir_attr.return_value = [
            SimpleNamespace(
                filename="unsafe",
                st_mode=stat.S_IFLNK,
            )
        ]

        receipt = SimpleNamespace(
            remote_root="/remote/project/experiment"
        )

        target = self.root / "download"

        with self.assertRaises(ValueError):
            self.controller.download_results(
                receipt, target
            )

        self.assertFalse(target.exists())

    def test_download_refuses_existing_directory(self):

        self.controller.verify = Mock()

        receipt = SimpleNamespace(
            remote_root="/remote/project/experiment"
        )

        with self.assertRaises(FileExistsError):
            self.controller.download_results(
                receipt, self.local
            )



if __name__ == "__main__":
    unittest.main()
