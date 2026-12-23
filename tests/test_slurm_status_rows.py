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


def test_pending_range_is_not_counted_twice_with_individual_tasks():
    from ppigfinder.integrations.remote.af3_slurm_status import (
        state_counts, status_rows)

    result = status_rows({
        "queue": [
            {"job_id": "9_1", "state": "RUNNING", "reason": "gn03"},
            {"job_id": "9_2", "state": "RUNNING", "reason": "gn03"},
            {"job_id": "9_[3-6%2]", "state": "PENDING", "reason": "JobArrayTaskLimit"},
        ],
        "accounting": [acct("9_1", "RUNNING", "0:0"), acct("9_2", "RUNNING", "0:0")]
        + [acct(f"9_{i}", "PENDING", "0:0") for i in (3, 4, 5, 6)],
    })
    counts = state_counts(result)
    assert counts == {"running": 2, "pending": 4, "completed": 0, "failed": 0}
    assert not any("[" in r["job_id"] for r in result)


def test_range_keeps_tasks_that_have_no_row_of_their_own():
    from ppigfinder.integrations.remote.af3_slurm_status import (
        state_counts, status_rows)

    result = status_rows({
        "queue": [{"job_id": "9_[3-9%2]", "state": "PENDING", "reason": "x"}],
        "accounting": [acct("9_3", "PENDING", "0:0"), acct("9_4", "PENDING", "0:0")],
    })
    assert state_counts(result)["pending"] == 7
    assert any(r["job_id"] == "9_[5-9]" for r in result)
