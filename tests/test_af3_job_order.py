import json
from pathlib import Path

from ppigfinder.integrations.remote import af3_job_order as order


def jobs(*names):
    return [{"name": n} for n in names]


def test_save_copy_and_load_round_trip(tmp_path):
    saved = order.save_order(jobs("Pair_B", "Pair A", "pair_c"), "My exp", tmp_path / "o")
    target = tmp_path / "results"
    target.mkdir()
    assert order.copy_order(saved, target)
    index = order.load_order(target)
    assert index == {"pair_b": 0, "pair_a": 1, "pair_c": 2} or index["pair_b"] < index["pair_c"]
    assert index[order.normalize_name("Pair A")] == 1


def test_sort_dirs_follows_original_list_not_alphabet(tmp_path):
    saved = order.save_order(jobs("zeta", "alpha", "mid"), "x", tmp_path / "o")
    root = tmp_path / "res"
    root.mkdir()
    dirs = []
    for n in ("alpha", "mid", "zeta", "other"):
        d = root / "part" / n
        d.mkdir(parents=True)
        dirs.append(d)
    order.copy_order(saved, root)
    sorted_dirs = order.sort_dirs(dirs, order.load_order(root))
    assert [d.name for d in sorted_dirs] == ["zeta", "alpha", "mid", "other"]


def test_without_order_file_nothing_changes(tmp_path):
    dirs = [tmp_path / "b", tmp_path / "a"]
    assert order.load_order(tmp_path) == {}
    assert order.sort_dirs(dirs, {}) == dirs


def test_missing_or_broken_file_is_ignored(tmp_path):
    (tmp_path / order.ORDER_FILE).write_text("not json")
    assert order.load_order(tmp_path) == {}
    assert not order.copy_order("", tmp_path)
    assert not order.copy_order(tmp_path / "nope.json", tmp_path)
