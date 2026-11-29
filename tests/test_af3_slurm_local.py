import os
from pathlib import Path
import subprocess

import pytest

pytestmark = pytest.mark.skipif(
    os.name != "posix",
    reason="Current HPC requires native POSIX/Slurm",
)

from ppigfinder.integrations.remote.af3_slurm_local import (
    LocalWorkspace,
    LocalAF3Slurm,
    execute_local,
)

from ppigfinder.integrations.remote.transport import (
    RemoteConnectionError,
)

from ppigfinder.integrations.af3.runner import (
    AF3RunnerConfig,
)

from ppigfinder.structure_prediction.af3_slurm_bundle import (
    AF3SlurmConfig,
    write_af3_slurm_bundle,
)


@pytest.fixture
def experiment(tmp_path):

    workspace = LocalWorkspace(
        "hpc-workspace",
        home=tmp_path,
    )

    submissions = []

    def run(argv, *, timeout):

        if argv[-1] == "--validate":
            return subprocess.CompletedProcess(
                argv, 0, "", ""
            )

        if argv[-1] == "--submit":

            submissions.append(argv)

            return subprocess.CompletedProcess(
                argv, 0, "12345\n", ""
            )

        return execute_local(argv, timeout=timeout)

    controller = LocalAF3Slurm(
        workspace,
        run=run,
    )

    bundle = write_af3_slurm_bundle(
        [{
            "name": "test_pair",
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
        }],
        tmp_path / "export",
        controller.bundle_path("experiment"),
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

    return controller, bundle, submissions


def test_stage_validate_submit_recover(experiment):

    controller, bundle, submissions = experiment

    receipt = controller.upload_bundle(
        bundle.root,
        "experiment",
    )

    assert controller.verify(receipt)

    controller.validate(receipt)

    with pytest.raises(ValueError):
        controller.submit(receipt)

    job_id = controller.submit(
        receipt,
        confirm=True,
    )

    assert job_id == "12345"

    with pytest.raises(RemoteConnectionError):
        controller.submit(receipt, confirm=True)

    assert len(submissions) == 1

    recovered, recovered_id, attempted = (
        controller.recover_bundle(bundle.root)
    )

    assert recovered == receipt
    assert recovered_id == job_id
    assert attempted


def test_results_retrieval(experiment, tmp_path):

    controller, bundle, _ = experiment

    receipt = controller.upload_bundle(
        bundle.root,
        "experiment",
    )

    root = Path(receipt.remote_root)

    (root / "results/model.cif").write_text(
        "test structure"
    )

    (root / "logs/job.out").write_text(
        "test log"
    )

    destination = tmp_path / "retrieved"

    report = controller.download_results(
        receipt,
        destination,
    )

    assert report["result_files"] == 1
    assert report["log_files"] == 1

    assert (
        destination / "results/model.cif"
    ).read_text() == "test structure"


def test_symlink_workspace_rejected(tmp_path):

    (tmp_path / "real").mkdir()

    (tmp_path / "linked").symlink_to(
        tmp_path / "real"
    )

    with pytest.raises(ValueError):

        LocalWorkspace(
            "linked",
            home=tmp_path,
        )


def test_existing_bundle_is_not_overwritten(experiment):

    controller, bundle, _ = experiment

    controller.upload_bundle(
        bundle.root,
        "experiment",
    )

    with pytest.raises(FileExistsError):

        controller.upload_bundle(
            bundle.root,
            "experiment",
        )
