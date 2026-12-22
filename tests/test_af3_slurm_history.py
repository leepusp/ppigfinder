import json
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ppigfinder.integrations.remote import af3_slurm_history as history
from ppigfinder.integrations.remote.af3_slurm_status import (
    state_counts, summary_text, task_multiplicity,
)


def record(part, job_id, group="exp", host="davinci", user="goka", **extra):
    data = {
        "group": group, "experiment": f"{group}_part{part:02d}", "part": part,
        "parts": 3, "jobs": 100, "tasks": 100, "host": host, "user": user,
        "remote_root": f"/home/{user}/runs/{group}_part{part:02d}",
        "local_bundle": f"/tmp/{group}_part{part:02d}", "job_id": job_id,
    }
    data.update(extra)
    return data


def test_add_merge_and_group(tmp_path):
    path = tmp_path / "h.json"
    history.add_record(record(1, ""), path)          # uploaded only
    history.add_record(record(1, "501"), path)       # later submitted
    history.add_record(record(2, "502"), path)
    history.add_record(record(1, "900", group="other", host="x"), path)

    data = history.load_records(host="davinci", user="goka", path=path)
    assert len(data) == 2
    assert [r["job_id"] for r in data] == ["501", "502"]

    groups = history.group_submissions(data)
    assert len(groups) == 1
    assert groups[0]["job_ids"] == ["501", "502"]
    assert groups[0]["jobs"] == 200
    assert "2 submissions" in groups[0]["label"]
    assert not os.path.exists(str(path) + ".tmp")


def test_history_file_has_no_secrets_and_is_private(tmp_path):
    path = tmp_path / "h.json"
    history.add_record(record(1, "7"), path)
    text = path.read_text()
    assert "password" not in text.lower()
    if os.name == "posix":
        assert (path.stat().st_mode & 0o077) == 0
    assert json.loads(text)["version"] == 1


def test_corrupt_history_is_ignored(tmp_path):
    path = tmp_path / "h.json"
    path.write_text("{broken")
    assert history.load_records(path=path) == []
    history.add_record(record(1, "7"), path)
    assert len(history.load_records(path=path)) == 1


def test_newest_group_first(tmp_path):
    path = tmp_path / "h.json"
    history.add_record(record(1, "1", group="old", created="2026-01-01T00:00:00"), path)
    history.add_record(record(1, "2", group="new", created="2026-12-01T00:00:00"), path)
    groups = history.group_submissions(history.load_records(path=path))
    assert [g["group"] for g in groups] == ["new", "old"]


def test_status_summary_counts_ranges():
    rows = [
        {"job_id": "1_1", "state": "RUNNING", "outcome": "In progress"},
        {"job_id": "1_[2-1000%1]", "state": "PENDING", "outcome": "In progress"},
        {"job_id": "2_[1-302%1]", "state": "PENDING", "outcome": "In progress"},
        {"job_id": "3_5", "state": "COMPLETED", "exit_code": "0:0", "outcome": "Success"},
        {"job_id": "3_6", "state": "TIMEOUT", "outcome": "Not successful"},
    ]
    assert task_multiplicity("1_[2-1000%1]") == 999
    assert task_multiplicity("1_[1-3,5,7-8]") == 6
    assert task_multiplicity("1_7") == 1
    assert state_counts(rows) == {
        "running": 1, "pending": 1301, "completed": 1, "failed": 1,
    }
    assert summary_text(rows).startswith("1304 tasks: 1 completed")


QtWidgets = pytest.importorskip("PyQt6.QtWidgets")
from ppigfinder.ui.af3_slurm_widget import AF3SlurmWidget


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def wait(app, widget):
    deadline = time.monotonic() + 15
    while widget.busy:
        app.processEvents()
        time.sleep(0.01)
        assert time.monotonic() < deadline
    app.processEvents()


@pytest.fixture
def widget(app, tmp_path):
    w = AF3SlurmWidget(lambda: [])
    w.transport = SimpleNamespace(
        profile=SimpleNamespace(host="davinci", username="goka"))
    w.controller = Mock()
    for part, job in ((1, "501"), (2, "502")):
        bundle = tmp_path / f"b{part}"
        bundle.mkdir()
        history.add_record(record(
            part, job, local_bundle=str(bundle),
            created=f"2026-12-21T21:0{part}:00"))
    return w


def test_ids_come_back_on_reconnect(widget):
    widget.fields["job_id"].clear()
    widget.refresh_history(autofill=True)
    assert widget.value("job_id") == "501,502"
    assert widget.history_combo.count() == 1


def test_load_selected_submission(widget):
    widget.refresh_history()
    widget.fields["job_id"].clear()
    widget.load_selected_submission()
    assert widget.value("job_id") == "501,502"


def test_other_user_history_is_not_offered(widget):
    widget.transport.profile.username = "someone_else"
    widget.refresh_history()
    assert widget.history_combo.count() == 0


def test_recover_ids_from_server(app, widget):
    widget.refresh_history()
    widget.controller.recover_bundle.side_effect = [
        (Mock(), "611", True), (Mock(), None, False)]
    widget.fields["job_id"].clear()
    widget.recover_group_ids()
    wait(app, widget)
    assert widget.value("job_id") == "611,502"  # part 2 keeps its known ID
    stored = history.load_records(host="davinci", user="goka")
    assert {r["job_id"] for r in stored} == {"611", "502"}


def test_download_all_parts_one_folder_each(app, widget, monkeypatch, tmp_path):
    widget.refresh_history()
    out = tmp_path / "downloads"
    out.mkdir()
    monkeypatch.setattr(QtWidgets.QFileDialog, "getExistingDirectory",
                        lambda *a, **k: str(out))
    monkeypatch.setattr(widget, "ask", lambda *_: True)
    widget.controller.recover_bundle.return_value = (Mock(), "1", True)
    widget.download_all_parts()
    wait(app, widget)
    assert widget.controller.download_results.call_count == 2
    targets = [c.args[1].name for c in widget.controller.download_results.call_args_list]
    assert targets[0].startswith("exp_part01_results_")
    assert targets[1].startswith("exp_part02_results_")
    assert "Downloaded 2 of 2" in widget.operation_status.text()


def test_download_continues_after_one_part_fails(app, widget, monkeypatch, tmp_path):
    widget.refresh_history()
    monkeypatch.setattr(QtWidgets.QFileDialog, "getExistingDirectory",
                        lambda *a, **k: str(tmp_path))
    monkeypatch.setattr(widget, "ask", lambda *_: True)
    widget.controller.recover_bundle.return_value = (Mock(), "1", True)
    widget.controller.download_results.side_effect = [OSError("boom"), {}]
    widget.download_all_parts()
    wait(app, widget)
    assert "Downloaded 1 of 2" in widget.operation_status.text()


def test_auto_refresh_only_when_idle_and_ids_present(app, widget):
    widget.fields["job_id"].setText("501,502")
    widget.controller.array_status.return_value = {"queue": [], "accounting": []}
    widget._auto_refresh_tick()
    wait(app, widget)                       # let the worker and its callback finish
    assert widget.controller.array_status.call_count == 2
    widget.fields["job_id"].clear()
    widget._auto_refresh_tick()             # no ids: nothing to do
    assert not widget.busy
    assert widget.controller.array_status.call_count == 2


def test_project_state_carries_submissions_and_restores_them(tmp_path, monkeypatch):
    import json as _json
    from ppigfinder.integrations.remote import af3_job_order as order_mod
    from ppigfinder.integrations.remote import af3_slurm_history as hist

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = AF3SlurmWidget(lambda: [])
    monkeypatch.setattr(w, "_identity", lambda: ("hpc.example", "ana"))
    order_file = order_mod.save_order([{"name": "zz"}, {"name": "aa"}], "g1", tmp_path / "o")
    w._remember({"group": "g1", "experiment": "g1-part1", "part": 1, "parts": 2, "jobs": 3,
                 "tasks": 3, "job_id": "11", "remote_root": "/r/g1-part1", "local_bundle": "",
                 "order_file": order_file})
    w._remember({"group": "g1", "experiment": "g1-part2", "part": 2, "parts": 2, "jobs": 3,
                 "tasks": 3, "job_id": "12", "remote_root": "/r/g1-part2", "local_bundle": ""})
    w._remember({"group": "other", "experiment": "other", "part": 1, "parts": 1, "jobs": 1,
                 "tasks": 1, "job_id": "99", "remote_root": "/r/other", "local_bundle": ""})
    w._project_groups.discard("other")        # not part of this project
    w.fields["job_id"].setText("11,12")

    state = w.project_state()
    saved = state["af3_submissions"]
    assert {r["job_id"] for r in saved["records"]} == {"11", "12"}
    assert saved["orders"]["g1"] == ["zz", "aa"]
    assert "password" not in _json.dumps(state).lower().replace("password_", "")
    _json.dumps(state)                         # must be serializable in the project file

    # a different computer: empty history
    monkeypatch.setenv("PPIGFINDER_AF3_HISTORY", str(tmp_path / "fresh.json"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    w2 = AF3SlurmWidget(lambda: [])
    monkeypatch.setattr(w2, "_identity", lambda: ("hpc.example", "ana"))
    assert hist.load_records() == []
    w2.restore_project_state(state)
    assert {r["job_id"] for r in hist.load_records()} == {"11", "12"}
    assert w2.value("job_id") == "11,12"
    assert w2.history_combo.count() == 1
    restored = [r for r in hist.load_records() if r.get("order_file")]
    assert restored and order_mod.load_order(Path(restored[0]["order_file"]).parent) is not None
    names = _json.loads(Path(restored[0]["order_file"]).read_text())["order"]
    assert names == ["zz", "aa"]
