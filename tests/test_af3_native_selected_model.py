import json

import pytest

from ppigfinder.services.alphafold_results_service import (
    AlphaFoldResultsService,
)


def write_summary(path, iptm, ranking):

    path.write_text(json.dumps({
        "iptm": iptm,
        "ptm": 0.58,
        "ranking_score": ranking,
        "chain_pair_iptm": [
            [0.8, iptm],
            [iptm, 0.8],
        ],
    }))


@pytest.fixture
def native_job(tmp_path):

    root = tmp_path / "results" / "job_001" / "prediction"
    root.mkdir(parents=True)

    (root / "prediction_model.cif").write_text("selected")

    write_summary(
        root / "prediction_summary_confidences.json",
        0.22,
        0.30,
    )

    (root / "ranking_scores.csv").write_text(
        "seed,sample,ranking_score\n"
        "1,0,0.27719050849450555\n"
        "1,1,0.2703909306691721\n"
        "1,2,0.2953849119391988\n"
    )

    for sample, iptm, ranking in (
        (0, 0.20, 0.28),
        (1, 0.20, 0.27),
        (2, 0.22, 0.30),
    ):

        directory = root / f"seed-1_sample-{sample}"
        directory.mkdir()

        (directory / "model.cif").write_text(
            f"sample {sample}"
        )

        write_summary(
            directory / "summary_confidences.json",
            iptm,
            ranking,
        )

    return tmp_path / "results", root


def test_selected_ranking(native_job):

    _, root = native_job

    row = AlphaFoldResultsService().parse_directory(root)

    assert row["ranking_score"] == pytest.approx(
        0.2953849119391988
    )

    assert row["iptm"] == 0.22
    assert row["cp_iptm"] == 0.22

    from pathlib import Path

    assert Path(row["model_file"]).name == (
        "prediction_model.cif"
    )


def test_one_record_per_prediction(native_job):

    root, _ = native_job

    rows = AlphaFoldResultsService().parse_root_sequential(
        root
    )

    assert len(rows) == 1


def test_samples_remain_accessible(native_job):

    root, job = native_job

    service = AlphaFoldResultsService()

    rows = service.parse_root_sequential(
        root,
        include_samples=True,
    )

    assert len(rows) == 4

    sample = service.parse_directory(
        job / "seed-1_sample-2"
    )

    assert sample["iptm"] == 0.22


def test_parallel_matches_sequential(native_job):

    root, _ = native_job

    service = AlphaFoldResultsService()

    for include_samples in (False, True):

        sequential = service.parse_root_sequential(
            root,
            include_samples=include_samples,
        )

        parallel = service.parse_root_parallel(
            root,
            workers=2,
            include_samples=include_samples,
        )

        assert sequential == parallel


def test_independent_sample_directory(native_job):

    _, job = native_job

    rows = AlphaFoldResultsService().parse_root_sequential(
        job / "seed-1_sample-2"
    )

    assert len(rows) == 1
    assert rows[0]["iptm"] == 0.22


def test_no_cross_sample_confidence_file(native_job):

    _, job = native_job

    (job / "seed-1_sample-0" / "confidences.json").write_text(
        json.dumps({"iptm": 0.99})
    )

    row = AlphaFoldResultsService().parse_directory(job)

    assert row["confidence_file"] is None
    assert row["iptm"] == 0.22


def test_multiple_independent_jobs(native_job):

    import shutil

    root, job = native_job

    second = root / "job_002" / "prediction"

    shutil.copytree(job, second)

    rows = AlphaFoldResultsService().parse_root_sequential(
        root
    )

    assert len(rows) == 2

    assert len({
        row["result_dir"] for row in rows
    }) == 2
