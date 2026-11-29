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
