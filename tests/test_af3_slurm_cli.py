import os
from pathlib import Path
from unittest.mock import Mock

import json
import subprocess

import pytest

from ppigfinder.integrations.remote.af3_slurm_cli import (
    parser,
    execute,
)

from ppigfinder.integrations.remote.af3_slurm_local import (
    LocalWorkspace,
    LocalAF3Slurm,
    execute_local,
)


@pytest.fixture
def controller(tmp_path):

    if os.name != "posix":
        pytest.skip("Local Slurm controller requires POSIX")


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

        return execute_local(
            argv, timeout=timeout
        )

    return (
        LocalAF3Slurm(workspace, run=run),
        submissions,
    )


@pytest.fixture
def prepared(tmp_path, controller):

    ctl, submissions = controller

    source = tmp_path / "input.json"

    source.write_text(json.dumps({
        "name": "test_pair",
        "dialect": "alphafold3",
        "version": 1,
        "modelSeeds": [1],
        "sequences": [
            {"protein": {
                "id": "A",
                "sequence": "ACDEFG",
            }},
            {"protein": {
                "id": "B",
                "sequence": "HIKLMN",
            }},
        ],
    }))

    bundle = tmp_path / "bundle"

    args = parser().parse_args([
        "prepare",
        "--json", str(source),
        "--name", "experiment",
        "--bundle", str(bundle),
        "--command",
        "af3 --json-path {json_path} "
        "--workdir {output_dir} "
        "--executor local",
        "--cpus", "4",
        "--memory", "16G",
        "--walltime", "01:00:00",
        "--gres", "gpu:1",
    ])

    result = execute(args, ctl)

    return ctl, submissions, bundle, result


def test_prepare_does_not_submit(prepared):

    ctl, submissions, bundle, result = prepared

    assert result["status"] == "PREPARED"
    assert result["submitted"] is False

    assert bundle.is_dir()
    assert (bundle / "SHA256SUMS").is_file()

    assert submissions == []


def test_submit_requires_confirmation():

    with pytest.raises(SystemExit):

        parser().parse_args([
            "submit", "bundle"
        ])


def test_cancel_requires_confirmation():

    with pytest.raises(SystemExit):

        parser().parse_args([
            "cancel", "12345"
        ])


def test_submit_and_recover(prepared):

    ctl, submissions, bundle, _ = prepared

    args = parser().parse_args([
        "submit", str(bundle), "--confirm"
    ])

    result = execute(args, ctl)

    assert result["job_id"] == "12345"

    recovered = execute(
        parser().parse_args([
            "recover", str(bundle)
        ]),
        ctl,
    )

    assert recovered["job_id"] == "12345"
    assert recovered["submission_attempted"]

    assert len(submissions) == 1


def test_duplicate_submission_rejected(prepared):

    ctl, submissions, bundle, _ = prepared

    args = parser().parse_args([
        "submit", str(bundle), "--confirm"
    ])

    execute(args, ctl)

    with pytest.raises(ValueError):

        execute(args, ctl)

    assert len(submissions) == 1


def test_download_results(prepared, tmp_path):

    ctl, _, bundle, result = prepared

    root = Path(
        result["receipt"]["remote_root"]
    )

    (root / "results/model.cif").write_text(
        "test structure"
    )

    (root / "logs/job.out").write_text(
        "test log"
    )

    destination = tmp_path / "download"

    downloaded = execute(
        parser().parse_args([
            "download", str(bundle),
            "--out", str(destination),
        ]),
        ctl,
    )

    assert downloaded["result_files"] == 1
    assert downloaded["log_files"] == 1

    assert (
        destination / "results/model.cif"
    ).read_text() == "test structure"


def test_status():

    ctl = Mock()

    ctl.array_status.return_value = {
        "job_id": "12345",
        "queue": [],
        "accounting": [{
            "state": "COMPLETED",
            "exit_code": "0:0",
        }],
    }

    result = execute(
        parser().parse_args([
            "status", "12345"
        ]),
        ctl,
    )

    assert result["job_id"] == "12345"

    ctl.array_status.assert_called_once_with(
        "12345"
    )
