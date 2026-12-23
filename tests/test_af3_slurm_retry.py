import os
import shutil
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from ppigfinder.integrations.af3.runner import AF3RunnerConfig
from ppigfinder.integrations.remote import af3_slurm_retry as retry
from ppigfinder.structure_prediction.af3_slurm_bundle import (
    AF3SlurmConfig, write_af3_slurm_bundle,
)

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def job(name, n=20):
    return {"name": name, "modelSeeds": [1], "dialect": "alphafold3", "version": 1,
            "sequences": [{"protein": {"id": "A", "sequence": "M" * n}},
                          {"protein": {"id": "B", "sequence": "K" * n}}]}


def resources(**kw):
    base = dict(cpus=1, memory="1G", walltime="00:10:00", gres="gpu:1", jobs_per_task=2,
                max_concurrent=1, gpu_retries=2, gpu_retry_wait=5)
    base.update(kw)
    return AF3SlurmConfig(**base)


def build(tmp_path, fail_times, message, **kw):
    """Bundle whose fake af3 fails ``fail_times`` times with ``message``."""

    fake = tmp_path / "fake_af3.sh"
    counter = tmp_path / "count"
    fake.write_text(
        "#!/usr/bin/env bash\n"
        f'n=$(cat "{counter}" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "{counter}"\n'
        'out="$2"\n'
        f'if (( n <= {fail_times} )); then echo "{message}" > "$out/attempt.err"; exit 1; fi\n'
        'echo ok > "$out/done"; exit 0\n'
    )
    fake.chmod(0o755)

    local = tmp_path / "local"
    remote = tmp_path / "remote"
    runner = AF3RunnerConfig(mode="custom", custom_command=f"{fake} {{json_path}} {{output_dir}}")
    write_af3_slurm_bundle([job("a"), job("b")], local, str(remote), runner, resources(**kw))
    shutil.copytree(local, remote)

    # `sleep` must not really wait in a test
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "sleep").write_text("#!/usr/bin/env bash\nexit 0\n")
    (bin_dir / "sleep").chmod(0o755)

    return remote, bin_dir, counter


def run_task(remote, bin_dir):
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
    return subprocess.run(["bash", str(remote / "tasks/task_000001.sh")],
                          capture_output=True, text=True, env=env, timeout=60)


def test_gpu_busy_failure_is_retried_until_it_passes(tmp_path):
    remote, bin_dir, counter = build(tmp_path, 1, "RESOURCE_EXHAUSTED: Out of memory")
    done = run_task(remote, bin_dir)
    assert done.returncode == 0, done.stderr
    assert "AF3_JOB_RETRY=job_000001 attempt=1" in done.stderr
    assert "AF3_JOB_PASS=job_000001" in done.stdout
    assert (remote / "results/job_000001/done").exists()
    assert not (remote / "results/job_000001/attempt.err").exists()   # partial output removed
    assert counter.read_text().strip() == "3"   # 1 failed + 1 retried + second prediction


def test_retries_are_limited(tmp_path):
    remote, bin_dir, _ = build(tmp_path, 99, "RESOURCE_EXHAUSTED: Out of memory")
    done = run_task(remote, bin_dir)
    assert done.returncode == 1
    assert done.stderr.count("AF3_JOB_RETRY=job_000001") == 2
    assert "AF3_JOB_FAIL=job_000001" in done.stderr


def test_other_failures_are_not_retried(tmp_path):
    remote, bin_dir, _ = build(tmp_path, 99, "ValueError: bad input")
    done = run_task(remote, bin_dir)
    assert done.returncode == 1
    assert "AF3_JOB_RETRY" not in done.stderr
    assert "AF3_JOB_FAIL=job_000001 rc=1" in done.stderr


def test_retry_off_keeps_the_previous_script(tmp_path):
    remote, bin_dir, _ = build(tmp_path, 1, "RESOURCE_EXHAUSTED", gpu_retries=0)
    text = (remote / "tasks/task_000001.sh").read_text()
    assert "while true" not in text and "AF3_JOB_RETRY" not in text
    assert run_task(remote, bin_dir).returncode == 1


def test_retry_settings_are_validated(tmp_path):
    runner = AF3RunnerConfig(mode="custom", custom_command="x {json_path} {output_dir}")
    for kw in ({"gpu_retries": -1}, {"gpu_retries": 99}, {"gpu_retry_wait": 1}):
        with pytest.raises(ValueError):
            write_af3_slurm_bundle([job("a")], tmp_path / f"b{len(kw)}{kw}", "/r", runner,
                                   resources(**kw))


def test_failed_tasks_and_their_predictions_are_found(tmp_path):
    remote, bin_dir, _ = build(tmp_path, 0, "x", jobs_per_task=1)
    local = tmp_path / "remote"           # a bundle with manifest.json and inputs/
    rows = [
        {"job_id": "11_1", "outcome": "Success"},
        {"job_id": "11_2", "outcome": "Not successful"},
        {"job_id": "12_2", "outcome": "Not successful"},        # another submission
        {"job_id": "11_[3-9%1]", "outcome": "In progress"},
    ]
    assert retry.failed_tasks(rows, "11") == {2}
    assert retry.failed_tasks(rows, "13") == set()
    payloads = retry.load_failed_jobs(local, {2})
    assert [p["name"] for p in payloads] == ["b"]
    with pytest.raises(OSError):
        retry.load_failed_jobs(tmp_path / "missing", {1})


def test_widget_loads_failed_predictions_into_submit_jobs(tmp_path, monkeypatch):
    pytest.importorskip("PyQt6.QtWidgets")
    from PyQt6 import QtWidgets
    from ppigfinder.integrations.remote import af3_slurm_history as history
    from ppigfinder.ui.af3_slurm_widget import AF3SlurmWidget

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setenv("PPIGFINDER_AF3_HISTORY", str(tmp_path / "hist.json"))
    remote, _, _ = build(tmp_path, 0, "x", jobs_per_task=1)
    w = AF3SlurmWidget(lambda: [])
    monkeypatch.setattr(w, "_identity", lambda: ("hpc", "ana"))
    history.add_record({"host": "hpc", "user": "ana", "group": "g", "experiment": "g", "part": 1,
                        "parts": 1, "jobs": 2, "tasks": 2, "job_id": "11",
                        "remote_root": "/r/g", "local_bundle": str(remote)})
    w.fields["job_id"].setText("11")

    w.load_failed_predictions()                                  # no status yet
    assert "Refresh array status" in w.operation_status.text()

    w.show_status({"accounting": [
        {"job_id": "11_1", "state": "COMPLETED", "exit_code": "0:0", "elapsed": "00:01:00"},
        {"job_id": "11_2", "state": "FAILED", "exit_code": "1:0", "elapsed": "00:00:15"}],
        "queue": []})
    w.load_failed_predictions()
    assert [j["name"] for j in w.jobs] == ["b"]
    assert w.workflow_tabs.currentIndex() == 1
    assert app is not None
