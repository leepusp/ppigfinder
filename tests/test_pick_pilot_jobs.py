import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "pick_pilot_jobs", Path(__file__).resolve().parents[1] / "scripts/tools/pick_pilot_jobs.py")
tool = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(tool)


def job(name, a, b):
    return {"name": name, "modelSeeds": [1], "dialect": "alphafold3", "version": 1,
            "sequences": [{"protein": {"id": "A", "sequence": "M" * a}},
                          {"protein": {"id": "B", "sequence": "K" * b}}]}


def make(tmp_path, sizes):
    d = tmp_path / "part01" / "inputs"
    d.mkdir(parents=True)
    for i, (a, b) in enumerate(sizes, 1):
        (d / f"job_{i:06d}.json").write_text(json.dumps(job(f"p{i}", a, b)))
    return tmp_path


def test_pilot_is_small_spread_and_sorted(tmp_path):
    root = make(tmp_path, [(100 + 10 * i, 100) for i in range(50)] + [(900, 900)])
    out = tmp_path / "pilot.json"
    assert tool.main(["--root", str(root), "--count", "5", "--max-tokens", "400", "--out", str(out)]) == 0
    chosen = json.loads(out.read_text())
    sizes = [tool.job_tokens(j) for j in chosen]
    assert len(chosen) == 5 and sizes == sorted(sizes)
    assert max(sizes) <= 400 and min(sizes) == 200       # smallest included, big one never


def test_fewer_than_count_takes_all_and_none_fails(tmp_path):
    root = make(tmp_path, [(50, 50), (60, 60)])
    out = tmp_path / "p.json"
    assert tool.main(["--root", str(root), "--count", "10", "--out", str(out)]) == 0
    assert len(json.loads(out.read_text())) == 2
    assert tool.main(["--root", str(root), "--max-tokens", "10", "--out", str(out)]) == 1


def test_no_limit_by_default_takes_the_smallest(tmp_path):
    root = make(tmp_path, [(600, 600), (700, 700), (800, 800)])
    out = tmp_path / "p.json"
    assert tool.main(["--root", str(root), "--count", "2", "--out", str(out)]) == 0
    assert [tool.job_tokens(j) for j in json.loads(out.read_text())] == [1200, 1600]
