import importlib.util
import json
from pathlib import Path

from ppigfinder.integrations.remote import af3_slurm_history as history

_SPEC = importlib.util.spec_from_file_location(
    "import_af3_bundles",
    Path(__file__).resolve().parents[1] / "scripts/tools/import_af3_bundles.py",
)
tool = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(tool)


def test_imported_bundles_appear_in_the_history_of_that_user(tmp_path):
    for i in (1, 2):
        d = tmp_path / "b" / f"af3_x_part0{i}"
        d.mkdir(parents=True)
        (d / "manifest.json").write_text(json.dumps(
            {"job_count": 5, "task_count": 3, "remote_root": f"/home/o/r/af3_x_part0{i}"}))
    hist = tmp_path / "h.json"

    done = tool.import_bundles("hpc", "ana", tmp_path / "b",
                               [("af3_x_part01", "11"), ("af3_x_part02", "12")], path=hist)

    assert [d[1] for d in done] == ["11", "12"]
    records = history.load_records("hpc", "ana", path=hist)
    assert {r["job_id"] for r in records} == {"11", "12"}
    assert all(r["parts"] == 2 and r["group"] == "af3_x" for r in records)
    assert history.load_records("hpc", "someone-else", path=hist) == []
    assert all(Path(r["local_bundle"], "manifest.json").exists() for r in records)


def test_job_id_must_be_a_number(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        tool.import_bundles("h", "u", tmp_path, [("x", "abc")], path=tmp_path / "h.json")
