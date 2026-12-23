from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import time

import pytest

QtWidgets = pytest.importorskip("PyQt6.QtWidgets")

from ppigfinder.ui.af3_slurm_widget import AF3SlurmWidget


@pytest.fixture(scope="module")
def app():
    return (
        QtWidgets.QApplication.instance()
        or QtWidgets.QApplication([])
    )


@pytest.fixture
def widget(app):
    return AF3SlurmWidget(lambda: [])


def wait_for_operations(app, widget):
    deadline = time.monotonic() + 15

    while widget.busy:
        app.processEvents()
        time.sleep(0.01)

        if time.monotonic() > deadline:
            pytest.fail("GUI operation timed out")

    app.processEvents()


def configure(widget):
    widget.backend.setCurrentIndex(
        widget.backend.findData("custom")
    )

    widget.fields["custom_command"].setText(
        "af3 --json-path {json_path} "
        "--workdir {output_dir} "
        "--stage all --executor local"
    )

    widget.set_jobs([{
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
    }])

    widget.fields["memory"].setText("16G")
    widget.fields["walltime"].setText("01:00:00")
    widget.fields["gres"].setText("gpu:1")

    controller = Mock()

    controller.bundle_path.side_effect = (
        lambda name: "/test/hpc/" + name
    )

    widget.controller = controller

    widget.fields["experiment"].setText(
        "test_experiment"
    )

    return controller


def test_execution_target(widget):

    widget.target.setCurrentIndex(
        widget.target.findData("current")
    )

    for key in ("host", "username", "port", "password"):
        assert widget.fields[key].isHidden()

    assert widget.auth.isHidden()

    state = widget.project_state()

    widget.target.setCurrentIndex(
        widget.target.findData("remote")
    )

    assert not widget.fields["host"].isHidden()

    widget.restore_project_state(state)

    assert widget.target.currentData() == "current"
    assert widget.transport is None


def test_custom_wrapper_fields(widget):

    configure(widget)

    widget.fields["model_dir"].setText("/old/models")
    widget.fields["db_dir"].setText("/old/databases")

    assert widget.fields["model_dir"].isHidden()
    assert widget.fields["db_dir"].isHidden()

    config = widget.runner_config()

    assert config.model_dir == ""
    assert config.db_dir == ""

    widget.fields["custom_command"].setText("af3")

    assert not widget.fields["model_dir"].isHidden()
    assert not widget.fields["db_dir"].isHidden()


def test_experiment_path(widget):

    configure(widget)

    assert widget.value("remote_root") == (
        "/test/hpc/test_experiment"
    )


def test_submission_cancelled(widget, monkeypatch):

    controller = configure(widget)

    monkeypatch.setattr(
        widget, "ask", lambda *_: False
    )

    widget.prepare_and_submit()

    assert not widget.busy
    assert widget.bundle is None

    controller.upload_bundle.assert_not_called()
    controller.submit.assert_not_called()


def test_async_submission(
    app, widget, monkeypatch, tmp_path
):

    controller = configure(widget)

    monkeypatch.setattr(
        Path, "home", lambda: tmp_path
    )

    monkeypatch.setattr(
        widget, "ask", lambda *_: True
    )

    receipt = SimpleNamespace(
        remote_root="/test/hpc/test_experiment"
    )

    controller.upload_bundle.return_value = receipt
    controller.submit.return_value = "12345"

    widget.prepare_and_submit()

    wait_for_operations(app, widget)

    assert widget.bundle is not None
    assert widget.bundle.root.is_dir()

    assert widget.value("job_id") == "12345"

    controller.upload_bundle.assert_called_once()

    controller.submit.assert_called_once_with(
        receipt, confirm=True
    )

    widget.prepare_and_submit()

    assert controller.submit.call_count == 1


def test_failed_staging_prevents_submission(
    app, widget, monkeypatch, tmp_path
):

    controller = configure(widget)

    monkeypatch.setattr(
        Path, "home", lambda: tmp_path
    )

    monkeypatch.setattr(
        widget, "ask", lambda *_: True
    )

    controller.upload_bundle.side_effect = (
        RuntimeError("Simulated staging failure")
    )

    widget.prepare_and_submit()

    wait_for_operations(app, widget)

    assert widget.value("job_id") == ""
    assert "ERROR:" in widget.log.toPlainText()

    controller.submit.assert_not_called()


def test_paper_workflow_tabs(widget):
    tabs = widget.workflow_tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == [
        "Connect", "Submit jobs", "Monitor", "Results"
    ]
    assert tabs.widget(0).isAncestorOf(widget.fields["host"])
    assert tabs.widget(0).isAncestorOf(widget.backend)
    assert tabs.widget(1).isAncestorOf(widget.jobs_table)
    assert tabs.widget(1).isAncestorOf(widget.fields["experiment"])
    assert tabs.widget(1).isAncestorOf(widget._quick_submit_button)
    assert tabs.widget(2).isAncestorOf(widget.fields["job_id"])
    assert tabs.widget(2).isAncestorOf(widget.log)
    assert "Download results and logs" in [
        button.text()
        for button in tabs.widget(3).findChildren(QtWidgets.QPushButton)
    ]
    widget.target.setCurrentIndex(widget.target.findData("current"))
    assert widget._quick_submit_button.text() == "Stage + Submit all"
    widget.target.setCurrentIndex(widget.target.findData("remote"))
    assert widget._quick_submit_button.text() == "Upload + Submit all"


def test_paper_input_preview_counts_stoichiometry(widget):
    widget.set_jobs([{
        "name": "complex",
        "sequences": [
            {"proteinChain": {"sequence": "ACDEFG", "count": 2}},
            {"proteinChain": {"sequence": "HIK", "count": 1}},
        ],
    }])
    assert len(widget.jobs) == 1
    assert widget.jobs_table.rowCount() == 1
    assert [widget.jobs_table.item(0, i).text() for i in (0, 1, 2, 4)] == [
        "complex", "3", "15", "Loaded"
    ]
    assert float(widget.jobs_table.item(0, 3).text()) > 0
    with pytest.raises(ValueError, match="No AF3 jobs supplied"):
        widget.set_jobs([])
    assert widget.jobs_table.rowCount() == 1
    assert len(widget.jobs) == 1


def test_preview_does_not_truncate_submission_inputs(widget):
    widget.set_jobs([
        {"name": f"job_{i}", "sequences": [
            {"proteinChain": {"sequence": "ACDEFG", "count": 1}}
        ]}
        for i in range(1001)
    ])
    assert len(widget.jobs) == 1001
    assert widget.jobs_table.rowCount() == 1000
    assert "first 1,000 shown" in widget.jobs_label.text()


def test_submit_preview_and_stage_only_labels(app, monkeypatch):
    calls = []
    monkeypatch.setattr(
        AF3SlurmWidget, "preview_runner_command",
        lambda self: calls.append("preview"),
    )
    widget = AF3SlurmWidget(lambda: [])
    try:
        assert widget.workflow_tabs.widget(1).isAncestorOf(widget._preview_submit_button)
        widget._preview_submit_button.click()
        assert calls == ["preview"]
        assert widget._stage_button.text() == "Upload bundle (no submission)"
        widget.target.setCurrentIndex(widget.target.findData("current"))
        assert widget._stage_button.text() == "Stage bundle (no submission)"
        assert widget.controller is None
    finally:
        widget.deleteLater()
        app.processEvents()


@pytest.mark.parametrize("target", ["remote", "current"])
def test_prepare_only_does_not_submit(app, widget, monkeypatch, tmp_path, target):
    widget.target.setCurrentIndex(widget.target.findData(target))
    controller = configure(widget)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    questions = []
    monkeypatch.setattr(
        widget, "ask", lambda title, message: questions.append((title, message)) or True,
    )
    receipt = SimpleNamespace(remote_root="/test/hpc/test_experiment")
    controller.upload_bundle.return_value = receipt

    widget._prepare_only_button.click()
    wait_for_operations(app, widget)

    assert questions and questions[0][0] == "Confirm AF3 transfer only"
    assert "No Slurm job will be submitted" in questions[0][1]
    assert widget.bundle.root.is_dir()
    assert widget.receipt is receipt
    assert widget.value("job_id") == ""
    assert "no job submitted" in widget.operation_status.text()
    controller.upload_bundle.assert_called_once()
    controller.submit.assert_not_called()


def test_transfer_only_cancellation_preserves_local_state(widget, monkeypatch):
    controller = configure(widget)
    monkeypatch.setattr(widget, "ask", lambda *_: False)
    widget.prepare_and_upload_only()
    assert widget.bundle is None
    assert widget.receipt is None
    controller.upload_bundle.assert_not_called()
    controller.submit.assert_not_called()


def _status():
    acc = [
        {"job_id": "7_1", "state": "COMPLETED", "exit_code": "0:0", "elapsed": "00:30:00"},
        {"job_id": "7_2", "state": "FAILED", "exit_code": "1:0", "elapsed": "00:00:15"},
        {"job_id": "7_3", "state": "RUNNING", "exit_code": "0:0", "elapsed": "00:05:00"},
        {"job_id": "7_4", "state": "PENDING", "exit_code": "", "elapsed": ""},
    ]
    return {"queue": [{"job_id": "7_3", "state": "RUNNING", "reason": "gn03"}], "accounting": acc}


def test_monitor_table_colors_filter_and_quiet_log(app, widget):
    widget.show_status(_status())
    table = widget.status_table
    assert table.rowCount() == 4
    assert table.item(0, 1).foreground().color().name() == "#1b5e20"   # completed
    assert table.item(1, 1).foreground().color().name() == "#b3261e"   # failed
    assert table.item(2, 1).foreground().color().name() == "#0b57d0"   # running
    assert table.item(3, 1).foreground().color().name() == "#a15c00"   # pending
    assert "STATUS_REFRESHED" in widget.log.toPlainText()
    assert '"accounting"' not in widget.log.toPlainText()               # raw JSON off by default

    def visible():
        return [not table.isRowHidden(i) for i in range(4)]

    widget.status_filter.setCurrentIndex(widget.status_filter.findData("failed"))
    assert visible() == [False, True, False, False]
    widget.status_filter.setCurrentIndex(widget.status_filter.findData("active"))
    assert visible() == [False, False, True, True]
    widget.status_filter.setCurrentIndex(widget.status_filter.findData("all"))
    assert all(visible())
    assert "4 tasks" in widget.status_summary.text()                    # summary ignores the filter


def test_monitor_raw_output_can_be_turned_on(app, widget):
    widget.raw_output.setChecked(True)
    widget.show_status(_status())
    assert '"accounting"' in widget.log.toPlainText()
