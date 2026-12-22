import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import pytest

from ppigfinder.integrations.af3.runner import AF3RunnerConfig
from ppigfinder.integrations.remote.af3_slurm_classes import (
    DAVINCI_MULTIMER, PartPlan, choose_class, describe_plans, job_tokens,
    load_custom_classes, plan_by_size,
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


def test_widget_shows_size_class_plan_and_requires_af3_wrapper(monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = AF3SlurmWidget(lambda: [])
    w.controller = Mock()
    w.controller.bundle_path.side_effect = lambda n: f"/remote/{n}"
    w.backend.setCurrentIndex(w.backend.findData("custom"))
    w.fields["custom_command"].setText(
        "af3 --json-path {json_path} --job-name {job_name} --workdir {output_dir} "
        "--stage all --executor local")
    w.fields["memory"].setText("128G")
    w.fields["walltime"].setText("04:00:00")
    w.fields["gres"].setText("shard:10")
    w.set_jobs([job("a", 100, 100), job("b", 600, 600)])
    w.size_classes.setCurrentIndex(w.size_classes.findData("davinci"))
    seen = []
    monkeypatch.setattr(w, "ask", lambda title, msg: seen.append(msg) or False)
    w.prepare_and_submit()
    assert seen and "Grouped by size, smallest first" in seen[0]
    assert "shard:50" in seen[0] and "Split into 2 submissions" in seen[0]
    # a non-af3 custom command must be refused, not silently submitted
    w.fields["custom_command"].setText("other --json-path {json_path} --workdir {output_dir}")
    seen.clear()
    w.prepare_and_submit()
    assert not seen and "af3" in w.operation_status.text()
