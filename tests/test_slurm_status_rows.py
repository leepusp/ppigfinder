from ppigfinder.integrations.remote.af3_slurm_status import status_rows


def rows(queue=(), accounting=()):
    result = status_rows({"queue": list(queue), "accounting": list(accounting)})
    return {row["job_id"]: row for row in result}


def acct(job_id, state, code):
    return {"job_id": job_id, "state": state, "exit_code": code, "elapsed": "00:01:00"}


def test_success_requires_completed_and_zero_exit():
    out = rows(accounting=[
        acct("1_0", "COMPLETED", "0:0"),
        acct("1_1", "FAILED", "1:0"),
        acct("1_2", "CANCELLED by 1000", "0:0"),
    ])
    assert out["1_0"]["outcome"] == "Success"
    assert out["1_1"]["outcome"] == "Not successful"
    assert out["1_2"]["state"] == "CANCELLED"
    assert out["1_2"]["outcome"] == "Not successful"


def test_live_queue_wins_and_hides_provisional_exit_code():
    out = rows(
        queue=[{"job_id": "1_0", "state": "RUNNING", "reason": "node"}],
        accounting=[acct("1_0", "RUNNING", "0:0")],
    )
    assert out["1_0"]["exit_code"] == ""
    assert out["1_0"]["outcome"] == "In progress"


def test_queue_only_job_without_accounting():
    out = rows(queue=[{"job_id": "2", "state": "PENDING", "reason": "Resources"}])
    assert out["2"]["outcome"] == "In progress"
