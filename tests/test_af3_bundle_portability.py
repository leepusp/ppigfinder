import json
import hashlib

import pytest

from ppigfinder.integrations.af3.runner import AF3RunnerConfig

from ppigfinder.structure_prediction.af3_slurm_bundle import (
    AF3SlurmConfig,
    write_af3_slurm_bundle,
)


def test_portable_bundle(tmp_path):

    root = tmp_path / "local experiment"

    remote = "/home/testuser/ppigfinder-runs/experiment"

    jobs = [{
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
    }]

    runner = AF3RunnerConfig(
        mode="official",
        python="/usr/bin/python3",
        script="/opt/af3/run_alphafold.py",
        model_dir="/data/models",
        db_dir="/data/databases",
    )

    resources = AF3SlurmConfig(
        cpus=4,
        memory="16G",
        walltime="01:00:00",
        gres="gpu:1",
    )

    result = write_af3_slurm_bundle(
        jobs,
        root,
        remote,
        runner,
        resources,
    )

    assert result.remote_root == remote

    manifest = json.loads(
        (root / "manifest.json").read_text()
    )

    assert manifest["remote_root"] == remote
    assert manifest["job_count"] == 1

    for path in root.rglob("*"):

        if path.is_file():

            assert b"\r\n" not in path.read_bytes()

    for line in (root / "SHA256SUMS").read_text().splitlines():

        digest, relative = line.split("  ", 1)

        assert hashlib.sha256(
            (root / relative).read_bytes()
        ).hexdigest() == digest

    assert remote in (root / "run_array.sh").read_text()

    with pytest.raises(ValueError):

        write_af3_slurm_bundle(
            jobs,
            tmp_path / "invalid",
            r"C:\Users\test\experiment",
            runner,
            resources,
        )
