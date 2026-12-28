"""Exercise a stale admin dialog using private HTTP and the real Policy database."""

from uuid import uuid4

from . import sources
from .contract_http import post, read, send
from .openapi import validate
from .training import finish_training, start_training, training_job, training_runtime


def exercise_revocation(stack, approved):
    admin = sources.ADMIN_SESSION
    path = "/admin/grants/{grant_id}/revoke"
    location = path.format(grant_id=approved["id"])
    unused = {"reason": "撤回未使用的授权"}

    def live_grant():
        page = read(stack, admin, "/admin/grants?state=IN_USE", "public")
        (grant,) = [g for g in page["items"] if g["id"] == approved["id"]]
        return grant

    # Only the private Runtime protocol is simulated. No Pod gets created.
    assert approved["state"] == "ACTIVE" and "active_training_id" not in approved
    spec = dict(
        gpu_count=1,
        project="fixture",
        script="train.py",
        args=[],
        cpu=1,
        memory_gib=2,
        minutes=5,
        training_grant_id=approved["id"],
    )
    validate("training", "TrainingSpec", spec)
    job = training_job(stack, "/training/jobs", spec, str(uuid4()))
    job_id = job["id"]
    (preparing,) = training_runtime(stack, "poll")["items"]
    assert preparing["id"] == job_id
    plan = start_training(stack, preparing)
    started = live_grant()
    assert started["active_training_id"] == job_id and started["run_deadline"] == plan["deadline"]

    for payload in (
        unused,
        {**unused, "stop_running": False},
        {**unused, "stop_running": True, "training_id": str(uuid4())},
    ):
        problem = post(stack, admin, location, "public", path, 409, payload, str(uuid4()))
        assert problem["code"] == "CONFLICT" and problem["details"]["reason"] == "grant_training_changed"
    for payload in ({**unused, "stop_running": True}, {**unused, "training_id": job_id}):
        status, error, _ = send(stack, admin, location, payload, str(uuid4()))
        assert status == 400 and error["code"] == "VALIDATION_FAILED"
    confirmed = dict(reason="停止本次训练", stop_running=True, training_id=job_id)
    status, _, _ = send(stack, sources.TRAINER_SESSION, location, confirmed, str(uuid4()))
    assert status == 403
    assert live_grant() == started and training_runtime(stack, "poll")["items"] == [plan]

    key = str(uuid4())
    result = post(stack, admin, location, "public", path, 200, confirmed, key)
    assert result["state"] == "REVOKED" and result["id"] == approved["id"]
    assert post(stack, admin, location, "public", path, 200, confirmed, key) == result
    finish_training(stack, job_id)
    print("PASS stale grant dialog, identity, explicit training stop, replay and retirement", flush=True)
