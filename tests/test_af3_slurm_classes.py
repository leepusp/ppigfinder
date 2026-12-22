import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import pytest

from ppigfinder.integrations.af3.runner import AF3RunnerConfig
from ppigfinder.integrations.remote.af3_slurm_classes import (
    DAVINCI_MULTIMER, PRESETS, PartPlan, SizeClass, build_classes, choose_class,
    describe_plans, job_tokens, load_custom_classes, plan_by_size, plan_sorted,
    save_classes, size_summary, suggest_classes,
)
from ppigfinder.integrations.remote.af3_slurm_split import submit_in_parts
from ppigfinder.structure_prediction.af3_slurm_bundle import AF3SlurmConfig


def job(name, a, b, copies=1):
    return {"name": name, "modelSeeds": [1], "sequences": [
        {"protein": {"id": ["A"] * copies if copies > 1 else "A", "sequence": "M" * a}},
        {"protein": {"id": "B", "sequence": "K" * b}},
    ], "dialect": "alphafold3", "version": 1}


class ClassTests(unittest.TestCase):

    def test_tokens_count_residues_times_copies(self):
        self.assertEqual(job_tokens(job("x", 100, 50)), 150)
        self.assertEqual(job_tokens(job("x", 100, 50, copies=2)), 250)

    def test_class_boundaries_match_the_davinci_policy(self):
        pick = lambda n: choose_class(n, DAVINCI_MULTIMER).max_tokens
        self.assertEqual(
            [pick(n) for n in (1, 700, 701, 900, 901, 1000, 1001, 1300, 1301, 4000)],
            [700, 700, 900, 900, 1000, 1000, 1300, 1300, None, None])
        big = choose_class(1500, DAVINCI_MULTIMER)
        self.assertEqual((big.gres, big.memory, big.cpus), ("shard:100", "384G", 16))
        self.assertIn("--xla-mem-fraction 0.50", DAVINCI_MULTIMER[0].extra_args)

    def make_plans(self, **kw):
        jobs = [job("big", 800, 700), job("small", 100, 100), job("mid", 300, 500),
                job("small2", 50, 60), job("mid2", 400, 450)]
        res = AF3SlurmConfig(cpus=1, memory="1G", walltime="01:00:00", gres="shard:1",
                             partition="max50", jobs_per_task=1, max_concurrent=6)
        run = AF3RunnerConfig(mode="custom", custom_command="af3 --json-path {json_path} --workdir {output_dir} --stage all --executor local")
        return plan_by_size(jobs, DAVINCI_MULTIMER, res, run, kw.get("max_tasks", 1000)), res

    def test_smallest_first_and_sorted_inside_each_class(self):
        plans, _ = self.make_plans()
        order = [j["name"] for p in plans for j in p.jobs]
        self.assertEqual(order, ["small2", "small", "mid", "mid2", "big"])
        self.assertEqual([p.label for p in plans],
                         ["up to 700 tokens", "701-900 tokens", "over 1300 tokens"])
        self.assertEqual([len(p.jobs) for p in plans], [2, 2, 1])

    def test_each_class_gets_its_resources_and_runner(self):
        plans, base = self.make_plans()
        small, mid, big = plans
        self.assertEqual((small.resources.memory, small.resources.gres), ("128G", "shard:50"))
        self.assertEqual(mid.resources.memory, "160G")
        self.assertEqual((big.resources.memory, big.resources.gres), ("384G", "shard:100"))
        self.assertEqual(small.resources.partition, "max50")
        self.assertEqual(small.resources.max_concurrent, 6)
        self.assertTrue(small.runner.custom_command.endswith("--executor local --xla-mem-fraction 0.50 --xla-preallocate true"))
        self.assertEqual(base.memory, "1G")                  # form values untouched

    def test_big_class_is_split_by_max_tasks(self):
        jobs = [job(f"p{i}", 100, 100) for i in range(7)]
        res = AF3SlurmConfig(cpus=1, memory="1G", walltime="01:00:00", gres="x")
        plans = plan_by_size(jobs, DAVINCI_MULTIMER, res,
                             AF3RunnerConfig(mode="custom", custom_command="af3"), 3)
        self.assertEqual([len(p.jobs) for p in plans], [3, 3, 1])
        self.assertIn("3 predictions", describe_plans(plans).splitlines()[0])

    def test_custom_file_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            self.assertEqual(load_custom_classes(path), ())
            path.write_text(json.dumps([
                {"label": "s", "max_tokens": 500, "cpus": 4, "memory": "64G",
                 "walltime": "04:00:00", "gres": "shard:20"},
                {"label": "l", "max_tokens": None, "cpus": 8, "memory": "128G",
                 "walltime": "1-00:00:00", "gres": "shard:60"}]))
            self.assertEqual(len(load_custom_classes(path)), 2)
            path.write_text(json.dumps([{"label": "s", "max_tokens": 500, "cpus": 4,
                "memory": "64G", "walltime": "04:00:00", "gres": "x"}]))
            with self.assertRaises(ValueError):
                load_custom_classes(path)                    # last must be open-ended
            path.write_text("{bad")
            with self.assertRaises(ValueError):
                load_custom_classes(path)

    def test_sorted_mode_keeps_form_resources_and_orders_by_size(self):
        jobs = [job("c", 500, 500), job("a", 10, 10), job("b", 100, 100), job("d", 600, 600)]
        res = AF3SlurmConfig(cpus=8, memory="64G", walltime="01:00:00", gres="gpu:1",
                             jobs_per_task=1)
        run = AF3RunnerConfig(mode="custom", custom_command="x {json_path} {output_dir}")
        plans = plan_sorted(jobs, res, run, 3)
        self.assertEqual([[j["name"] for j in p.jobs] for p in plans], [["a", "b", "c"], ["d"]])
        self.assertTrue(all(p.resources is res and p.runner is run for p in plans))
        self.assertIn("median", size_summary(jobs))

    def test_suggest_classes_uses_the_real_distribution(self):
        jobs = [job(f"p{i}", 50 * (i + 1), 50 * (i + 1)) for i in range(30)]   # 100..3000 tokens
        base = SizeClass("", None, 8, "128G", "12:00:00", "gpu:1", "", "q1")
        classes = suggest_classes(jobs, 3, base)
        self.assertEqual(len(classes), 3)
        limits = [c.max_tokens for c in classes]
        self.assertIsNone(limits[-1])
        self.assertTrue(limits[0] < limits[1])
        self.assertTrue(all(l % 100 == 0 for l in limits[:-1]))
        self.assertTrue(all((c.cpus, c.memory, c.partition) == (8, "128G", "q1") for c in classes))
        build_classes([[c.max_tokens or "", c.partition, c.cpus, c.memory, c.walltime, c.gres, ""] for c in classes])
        self.assertEqual(len(suggest_classes([], 3, base)), 1)

    def test_suggest_with_reference_scales_resources_with_size(self):
        jobs = [job(f"p{i}", 50 * (i + 1), 50 * (i + 1)) for i in range(30)]
        base = SizeClass("", None, 8, "128G", "12:00:00", "gpu:1", "", "q1")
        ref = DAVINCI_MULTIMER
        classes = suggest_classes(jobs, 3, base, ref)
        mems = [int(c.memory[:-1]) for c in classes]
        self.assertEqual(mems, sorted(mems))
        self.assertGreater(mems[-1], mems[0])
        biggest = max(job_tokens(j) for j in jobs)
        self.assertEqual(classes[-1].gres, choose_class(biggest, ref).gres)
        self.assertTrue(all(c.partition == "q1" for c in classes))   # ref has no partition
        build_classes([[c.max_tokens or "", c.partition, c.cpus, c.memory, c.walltime, c.gres, c.extra_args]
                       for c in classes])

    def test_build_and_save_classes_validate_input(self):
        rows = [["500", "", "4", "64G", "04:00:00", "gpu:1", ""],
                ["", "big", "16", "256G", "2-00:00:00", "gpu:2", "--flag"]]
        classes = build_classes(rows)
        self.assertEqual([c.label for c in classes], ["up to 500 tokens", "over 500 tokens"])
        self.assertEqual(classes[1].partition, "big")
        for bad in ([["x", "", "4", "64G", "04:00:00", "gpu:1", ""]],
                    [["", "", "4", "64 G", "04:00:00", "gpu:1", ""]],
                    [["", "", "4", "64G", "4h", "gpu:1", ""]],
                    [["900", "", "4", "64G", "04:00:00", "gpu:1", ""],
                     ["500", "", "4", "64G", "04:00:00", "gpu:1", ""],
                     ["", "", "4", "64G", "04:00:00", "gpu:1", ""]],
                    [["500", "", "4", "64G", "04:00:00", "gpu:1", ""]]):
            with self.assertRaises(ValueError):
                build_classes(bad)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.json"
            save_classes(classes, path)
            self.assertEqual(load_custom_classes(path), classes)

    def test_every_builtin_preset_is_valid(self):
        for name, classes in PRESETS.items():
            rows = [[c.max_tokens or "", c.partition, c.cpus, c.memory, c.walltime, c.gres, c.extra_args]
                    for c in classes]
            build_classes(rows)

    def test_class_partition_overrides_form_partition(self):
        cls = (SizeClass("s", 100, 2, "8G", "01:00:00", "gpu:1", "", "small-q"),
               SizeClass("l", None, 4, "16G", "02:00:00", "gpu:1"))
        res = AF3SlurmConfig(cpus=1, memory="1G", walltime="01:00:00", gres="x", partition="form-q")
        plans = plan_by_size([job("a", 10, 10), job("b", 500, 500)], cls, res,
                             AF3RunnerConfig(mode="custom", custom_command="c"), 10)
        self.assertEqual([p.resources.partition for p in plans], ["small-q", "form-q"])

    def test_submit_in_parts_uses_each_parts_own_resources(self):
        plans, base = self.make_plans()
        controller = Mock()
        controller.bundle_path.side_effect = lambda n: f"/remote/{n}"
        controller.submit.side_effect = ["1", "2", "3"]
        with tempfile.TemporaryDirectory() as d:
            records = submit_in_parts(controller, plans, "exp", Mock(), base, workdir=d,
                                      report=lambda m: None)
            self.assertEqual([r["size_class"] for r in records], [p.label for p in plans])
            scripts = sorted(Path(d).glob("experiment-*/exp_part*/run_array.sh"), key=lambda p: p.parent.name)
            text = [s.read_text() for s in scripts]
            self.assertIn("--mem=128G", text[0])
            self.assertIn("--gres=shard:50", text[0])
            self.assertIn("--mem=160G", text[1])
            self.assertIn("--mem=384G", text[2])
            task = (scripts[2].parent / "tasks" / "task_000001.sh").read_text()
            self.assertIn("--xla-mem-fraction 0.95 --xla-preallocate true", task)


QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
from ppigfinder.ui.af3_slurm_widget import AF3SlurmWidget

_APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def make_widget(command):
    w = AF3SlurmWidget(lambda: [])
    w.controller = Mock()
    w.controller.bundle_path.side_effect = lambda n: f"/remote/{n}"
    w.backend.setCurrentIndex(w.backend.findData("custom"))
    w.fields["custom_command"].setText(command)
    w.fields["memory"].setText("128G")
    w.fields["walltime"].setText("04:00:00")
    w.fields["gres"].setText("shard:10")
    w.set_jobs([job("a", 100, 100), job("b", 600, 600)])
    return w


CMD = ("af3 --json-path {json_path} --job-name {job_name} --workdir {output_dir} "
       "--stage all --executor local")


def test_widget_size_classes_table_shows_plan(monkeypatch):
    save_classes(PRESETS["davinci (af3 wrapper policy for complexes)"])
    w = make_widget(CMD)
    w.size_classes.blockSignals(True)
    w.size_classes.setCurrentIndex(w.size_classes.findData("table"))
    w.size_classes.blockSignals(False)
    seen = []
    monkeypatch.setattr(w, "ask", lambda title, msg: seen.append(msg) or False)
    w.prepare_and_submit()
    assert seen and "Grouped by size, smallest first" in seen[0]
    assert "shard:50" in seen[0] and "Split into 2 submissions" in seen[0]


def test_extra_arguments_need_the_custom_command_backend(monkeypatch):
    save_classes(PRESETS["davinci (af3 wrapper policy for complexes)"])
    w = make_widget(CMD)
    w.size_classes.blockSignals(True)
    w.size_classes.setCurrentIndex(w.size_classes.findData("table"))
    w.size_classes.blockSignals(False)
    w.backend.setCurrentIndex(w.backend.findData("official"))
    monkeypatch.setattr(w, "command_preview", lambda: (["x"], None))   # skip path checks
    seen = []
    monkeypatch.setattr(w, "ask", lambda title, msg: seen.append(msg) or False)
    w.prepare_and_submit()
    assert not seen and "Extra command arguments" in w.operation_status.text()


def test_widget_sort_mode_orders_without_a_table(monkeypatch):
    w = make_widget(CMD)
    w.size_classes.setCurrentIndex(w.size_classes.findData("sort"))
    seen = []
    monkeypatch.setattr(w, "ask", lambda title, msg: seen.append(msg) or False)
    w.prepare_and_submit()
    # one submission: the normal confirmation, no table, no class dialog
    assert seen and "Predictions: 2" in seen[0] and "Grouped" not in seen[0]
    w.fields["max_array_tasks"].setValue(1)
    seen.clear()
    w.prepare_and_submit()
    assert "Sorted by size, smallest first" in seen[0] and "Split into 2 submissions" in seen[0]
    assert "median" in seen[0]


def test_dialog_suggests_classes_from_loaded_jobs():
    from ppigfinder.ui.af3_size_classes_dialog import SizeClassesDialog
    base = SizeClass("", None, 6, "96G", "08:00:00", "gpu:1", "", "")
    jobs = [job(f"p{i}", 50 * (i + 1), 50 * (i + 1)) for i in range(30)]
    dialog = SizeClassesDialog(None, jobs=jobs, defaults=base)
    assert dialog.table.rowCount() == 3            # first use: suggested automatically
    classes = dialog.classes()
    assert all(c.memory == "96G" and c.cpus == 6 for c in classes)
    dialog.suggest_count.setValue(2)
    dialog.suggest()
    assert dialog.table.rowCount() == 2
    dialog.reference.setCurrentIndex(dialog.reference.findData("davinci (af3 wrapper policy for complexes)"))
    dialog.suggest_count.setValue(3)
    dialog.suggest()
    gres = [dialog.table.item(r, 5).text() for r in range(dialog.table.rowCount())]
    assert gres[0] != gres[-1]
    dialog.suggest_count.setValue(2)
    dialog.reference.setCurrentIndex(0)
    dialog.suggest()
    dialog.save_and_close()
    assert len(load_custom_classes()) == 2


def test_no_classes_defined_gives_a_clear_message(monkeypatch):
    w = make_widget(CMD)
    w.size_classes.blockSignals(True)
    w.size_classes.setCurrentIndex(w.size_classes.findData("table"))
    w.size_classes.blockSignals(False)
    w.prepare_and_submit()
    assert "Edit size classes" in w.operation_status.text()


def test_download_copies_the_original_order_next_to_the_results(tmp_path):
    from types import SimpleNamespace
    from ppigfinder.integrations.remote import af3_job_order as order_mod

    w = make_widget(CMD)
    saved = order_mod.save_order([job("zz", 5, 5), job("aa", 5, 5)], "e", tmp_path / "o")
    w._order_files["/remote/exp"] = saved
    target = tmp_path / "results"
    target.mkdir()
    controller = Mock()
    controller.download_results.return_value = {"files": 1}
    receipt = SimpleNamespace(remote_root="/remote/exp")
    assert w._download_and_order(controller, receipt, target) == {"files": 1}
    assert order_mod.load_order(target) == {"zz": 0, "aa": 1}
    # no order known: results are still downloaded, nothing is added
    other = tmp_path / "r2"
    other.mkdir()
    w._download_and_order(controller, SimpleNamespace(remote_root="/remote/none"), other)
    assert order_mod.load_order(other) == {}
