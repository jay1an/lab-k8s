#!/usr/bin/env python3
"""One-subject Cloud exchange revocation and DAV retirement.

This module is intentionally independent of the coordinator's field scripts.
Production callers inject adapters that pin one Kubernetes namespace/Secret
and one Nextcloud mount/user; the local tests provide in-memory adapters.
It never re-enables a credential and never deletes a PVC, PV, home or backup.

The adapter contract is deliberately narrow.  Every call receives an explicit
``timeout`` (seconds); adapters must bound all network/CLI I/O with it.  The
orchestrator adds bounded retry/backoff around them, records each confirmed
step in a crash-safe journal, and refuses to continue on a changed grant.
"""
from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mount_binding

NAME = "我的实验文件"
AUTH_KEYS = {
    "enabled", "nc_uid", "storage_id", "generation", "username", "password_sha256",
}


class Conflict(RuntimeError):
    """Identity, volume, generation or mount evidence changed; stop and inspect."""


class RevokeIncomplete(RuntimeError):
    """The bounded retry loop exhausted; the journal has the remaining step."""


class RevokeAdapters:
    """Production implementations inject these methods.

    Required minimal permissions:
    - Kubernetes (namespace scoped): get/patch only the named DAV auth Secret,
      get the named Deployment/Service, list/get Pods, and after mount removal
      delete the exact Deployment/Service/auth Secret.  No PVC/PV/home writes.
    - Nextcloud: files_external list/delete for the pinned mount id, and only
      for a full-account disable, user:disable/readback for the pinned nc_uid.
    - No shared builder or cluster-wide role removal; no central field script.
    """

    def publish_disabled(self, auth, *, timeout):
        raise NotImplementedError

    def confirm_disabled(self, expected_auth, old_credential, *, timeout):
        """Return None until the actual service rejects the old credential.

        Return an observation with:
          secret_auth: the Secret/auth document read back;
          desired_replicas: desired DAV replicas;
          ready_replicas: ready DAV replicas;
          old_credential_statuses: one status for every ready replica.
        """
        raise NotImplementedError

    def list_mounts(self, *, timeout):
        raise NotImplementedError

    def delete_mount(self, mount_id, *, timeout):
        raise NotImplementedError

    def disable_account(self, user, *, timeout):
        raise NotImplementedError

    def confirm_account_disabled(self, user, *, timeout):
        """Return None until the target account and its old sessions are gone.

        Return an observation with disabled=true and
        old_session_statuses=[...] (all 401/403).  If provided,
        other_session_status must remain 200/207 for the control user.
        """
        raise NotImplementedError

    def retire_dav(self, grant, *, timeout):
        raise NotImplementedError

    def confirm_dav_retired(self, grant, *, timeout):
        """Return None until DAV no longer holds the volume or old credential.

        Required observation keys: deployment_present, service_present,
        auth_secret_present (all false) and pods_holding_claim (0).
        """
        raise NotImplementedError


def _positive_int(value, name):
    if type(value) is not int or value <= 0:
        raise Conflict("%s must be a positive integer" % name)
    return value


def _load_plan(state):
    try:
        value = json.loads((Path(state) / "plan.json").read_text())
    except Exception as exc:
        raise Conflict("revocation plan is unreadable: %s" % exc) from None
    if not isinstance(value, dict):
        raise Conflict("revocation plan must be an object")
    return value


def _build_grant(plan, generation, mount_id, full_account):
    generation = _positive_int(generation, "generation")
    mount_id = _positive_int(int(str(mount_id)) if str(mount_id).isdigit() else 0, "mount_id")
    if type(full_account) is not bool:
        raise Conflict("full_account must be a boolean")
    try:
        binding = plan["binding"]
        exchange = plan["exchange"]
        sid = plan["storage_id"]
        backend = mount_binding.backend_for_plan(plan)
        grant = {
            "storage_id": sid,
            "coder_uuid": binding["coder_uuid"],
            "nc_uid": binding["nc_uid"],
            "posix_uid": binding["posix_uid"],
            "generation": generation,
            "claim": exchange["claim"],
            "pvc_uid": exchange["pvc_uid"],
            "volume_handle": exchange["volume_handle"],
            "namespace": plan["namespace"],
            "host": plan["nextcloud"]["host"],
            "root": plan["nextcloud"]["root"],
            "backend": backend,
            "mount_id": str(mount_id),
            "full_account": full_account,
        }
    except (KeyError, TypeError, mount_binding.BindingError):
        raise Conflict("revocation plan is missing pinned identity/volume fields") from None
    if binding.get("storage_id") != sid or exchange.get("storage_id") != sid:
        raise Conflict("plan storage_id differs from binding/exchange")
    if exchange.get("claim") != "exchange-" + sid:
        raise Conflict("plan claim is not the exchange claim for this storage_id")
    if binding.get("generation") != generation or exchange.get("generation") != generation:
        raise Conflict("plan binding/exchange generation does not match the grant")
    if plan.get("namespace") != "coder-u-" + str(binding.get("coder_uuid")):
        raise Conflict("plan namespace is not derived from coder_uuid")
    if binding.get("posix_uid") != exchange.get("posix_uid"):
        raise Conflict("plan UID is inconsistent")
    if plan["nextcloud"].get("root") != "/" + sid:
        raise Conflict("Nextcloud root is not the fixed storage root")
    if plan.get("single_account") is True and backend != mount_binding.SCOPED_BACKEND:
        raise Conflict("single-account plan does not use the targeted DAV backend")
    if plan.get("service", {}).get("name") != "exchange-dav-" + sid:
        raise Conflict("DAV Service name does not match the storage_id")
    if not isinstance(grant["pvc_uid"], str) or not grant["pvc_uid"]:
        raise Conflict("plan PVC UID is missing")
    if not isinstance(grant["volume_handle"], str) or not grant["volume_handle"]:
        raise Conflict("plan volume handle is missing")
    return grant


def _plan_matches(plan, grant):
    if plan.get("mode") == "active":
        allowed = (plan.get("generation") == grant["generation"] and plan.get("enabled") is True)
    elif plan.get("mode") == "revoked":
        allowed = (plan.get("generation") == grant["generation"] + 1 and plan.get("enabled") is False)
    else:
        allowed = False
    if not allowed:
        raise Conflict("plan is not active at the grant generation or revoked at the next generation")
    try:
        binding = plan["binding"]
        exchange = plan["exchange"]
    except (KeyError, TypeError):
        raise Conflict("plan identity/volume fields are missing") from None
    checks = (
        ("storage_id", plan.get("storage_id"), grant["storage_id"]),
        ("binding.storage_id", binding.get("storage_id"), grant["storage_id"]),
        ("binding.coder_uuid", binding.get("coder_uuid"), grant["coder_uuid"]),
        ("binding.nc_uid", binding.get("nc_uid"), grant["nc_uid"]),
        ("binding.posix_uid", binding.get("posix_uid"), grant["posix_uid"]),
        ("binding.generation", binding.get("generation"), grant["generation"]),
        ("exchange.storage_id", exchange.get("storage_id"), grant["storage_id"]),
        ("exchange.posix_uid", exchange.get("posix_uid"), grant["posix_uid"]),
        ("exchange.generation", exchange.get("generation"), grant["generation"]),
        ("exchange.claim", exchange.get("claim"), grant["claim"]),
        ("exchange.pvc_uid", exchange.get("pvc_uid"), grant["pvc_uid"]),
        ("exchange.volume_handle", exchange.get("volume_handle"), grant["volume_handle"]),
        ("namespace", plan.get("namespace"), grant["namespace"]),
        ("nextcloud.host", plan.get("nextcloud", {}).get("host"), grant["host"]),
        ("nextcloud.root", plan.get("nextcloud", {}).get("root"), grant["root"]),
        ("nextcloud.backend", plan.get("nextcloud", {}).get("nextcloud_backend") or "dav", grant["backend"]),
        ("service.name", plan.get("service", {}).get("name"), "exchange-dav-" + grant["storage_id"]),
    )
    for name, actual, expected in checks:
        if actual != expected:
            raise Conflict("grant field changed: " + name)
    return plan


def _auth_matches(auth, grant):
    return (
        isinstance(auth, dict)
        and set(auth) == AUTH_KEYS
        and auth.get("enabled") is False
        and auth.get("nc_uid") == grant["nc_uid"]
        and auth.get("storage_id") == grant["storage_id"]
        and auth.get("generation") == grant["generation"] + 1
        and auth.get("username") == grant["nc_uid"]
        and isinstance(auth.get("password_sha256"), str)
        and bool(auth.get("password_sha256"))
    )


def _load_auth(state, grant):
    try:
        auth = json.loads((Path(state) / "auth.json").read_text())
    except Exception as exc:
        raise Conflict("disabled auth document is unreadable: %s" % exc) from None
    if not _auth_matches(auth, grant):
        raise Conflict("disabled auth document has a different identity or generation")
    return auth


def _credential_matches(credential, grant):
    return (
        isinstance(credential, dict)
        and credential.get("generation") == grant["generation"]
        and credential.get("username") == grant["nc_uid"]
        and isinstance(credential.get("password"), str)
        and bool(credential.get("password"))
    )


def _load_old_credential(state, grant, explicit=None):
    state = Path(state)
    if explicit is not None:
        if not _credential_matches(explicit, grant):
            raise Conflict("explicit old credential does not match the pinned grant")
        return explicit
    candidates = [
        state / "nextcloud-credential.json",
        state / "snapshots" / ("generation-%d" % grant["generation"]) / "nextcloud-credential.json",
    ]
    for path in candidates:
        if path.exists():
            try:
                credential = json.loads(path.read_text())
            except Exception as exc:
                raise Conflict("old credential is unreadable: %s" % exc) from None
            if _credential_matches(credential, grant):
                return credential
    raise Conflict("old credential for the pinned generation is unavailable; pass it explicitly")


def _journal_path(state, grant):
    return Path(state) / ("exchange-revoke-%d.json" % grant["generation"])


def _persist(path, record):
    path = Path(path)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(json.dumps(record, indent=2, sort_keys=True).encode())
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(handle.name, path)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _load_or_create_job(path, grant):
    if not path.exists():
        return {"grant": grant, "phase": "pending", "attempts": 0,
                "confirmed": [], "pending_step": "start"}
    try:
        job = json.loads(path.read_text())
    except Exception as exc:
        raise Conflict("revocation journal is unreadable: %s" % exc) from None
    if not isinstance(job, dict):
        raise Conflict("revocation journal is malformed")
    old_grant = job.get("grant")
    if isinstance(old_grant, dict) and "backend" not in old_grant:
        # R50-12 journals predate the explicit backend field; backend is
        # derivable from the current plan and the grant is otherwise pinned.
        completed = dict(old_grant)
        completed["backend"] = grant["backend"]
        job["grant"] = completed
    if job.get("grant") != grant:
        raise Conflict("revocation journal belongs to a different grant")
    if not isinstance(job.get("confirmed"), list):
        raise Conflict("revocation journal is malformed")
    return job


def _wait(check, timeout, poll, sleep):
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("confirmation timed out")
        value = check(remaining)
        if value is not None:
            return value
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("confirmation timed out")
        sleep(min(poll, remaining))


def _identity_fields(auth):
    if not isinstance(auth, dict):
        return None
    return auth.get("storage_id"), auth.get("nc_uid"), auth.get("username")


def _check_disabled_evidence(evidence, expected_auth):
    if evidence is None:
        return None
    if not isinstance(evidence, dict):
        raise Conflict("published Secret evidence is malformed")
    if set(evidence) - {"secret_auth", "desired_replicas", "ready_replicas", "old_credential_statuses"}:
        return None
    secret_auth = evidence.get("secret_auth")
    if secret_auth is not None:
        if _identity_fields(secret_auth) != _identity_fields(expected_auth):
            raise Conflict("published Secret identity does not match the bound subject")
    if secret_auth != expected_auth:
        return None
    desired = evidence.get("desired_replicas")
    ready = evidence.get("ready_replicas")
    statuses = evidence.get("old_credential_statuses")
    if type(desired) is not int or type(ready) is not int or desired <= 0:
        return None
    if ready != desired or not isinstance(statuses, list) or len(statuses) != ready:
        return None
    if not all(type(status) is int and status in (401, 403) for status in statuses):
        return None
    return evidence


def _check_account_evidence(evidence):
    if evidence is None:
        return None
    if not isinstance(evidence, dict) or evidence.get("disabled") is not True:
        return None
    if set(evidence) - {"disabled", "old_session_statuses", "other_session_status"}:
        return None
    statuses = evidence.get("old_session_statuses")
    if (not isinstance(statuses, list) or not statuses
            or not all(type(status) is int and status in (401, 403) for status in statuses)):
        return None
    if "other_session_status" in evidence:
        if type(evidence["other_session_status"]) is not int:
            return None
    if "other_session_status" in evidence and evidence["other_session_status"] not in (200, 207):
        raise Conflict("control user/session was affected by account disable")
    return evidence


def _mount_binding_check(state, plan, grant):
    try:
        binding = mount_binding.load(state)
    except mount_binding.BindingError as exc:
        raise Conflict("trusted Nextcloud mount binding is invalid: %s" % exc) from None
    if binding is None:
        if plan.get("single_account") is True:
            raise Conflict("single-account trusted Nextcloud mount binding is missing")
        return None
    try:
        mount_binding.plan_matches(state, plan, binding)
    except mount_binding.BindingError as exc:
        raise Conflict("Nextcloud mount binding does not match the plan: %s" % exc) from None
    expected = {
        "mount_id": grant["mount_id"],
        "backend": grant["backend"],
        "user": grant["nc_uid"],
        "host": grant["host"],
        "root": grant["root"],
        "storage_id": grant["storage_id"],
        "namespace": grant["namespace"],
    }
    for key, value in expected.items():
        if str(binding.get(key)) != str(value):
            raise Conflict("trusted Nextcloud mount binding %s differs from the grant" % key)
    return binding


def _mount_state(mounts, grant):
    if not isinstance(mounts, list):
        raise Conflict("Nextcloud mount list is not a list")
    target_seen = 0
    for mount in mounts:
        if not isinstance(mount, dict) or mount.get("mount_id") is None:
            raise Conflict("Nextcloud mount record is malformed")
        mount_id = str(mount["mount_id"])
        mount_point = mount.get("mount_point")
        if not isinstance(mount_point, str):
            raise Conflict("Nextcloud mount point is not a string")
        named = mount_point.strip("/") == NAME
        users = mount.get("applicable_users") or []
        groups = mount.get("applicable_groups") or []
        if not isinstance(users, list) or not isinstance(groups, list):
            raise Conflict("Nextcloud mount users/groups are not lists")
        if any(not isinstance(user, str) for user in users) or any(not isinstance(group, str) for group in groups):
            raise Conflict("Nextcloud mount users/groups contain non-strings")
        if mount_id == grant["mount_id"]:
            target_seen += 1
            config = mount.get("configuration")
            if not isinstance(config, dict):
                raise Conflict("Nextcloud mount configuration is malformed")
            if not isinstance(mount.get("storage"), str):
                raise Conflict("Nextcloud mount storage type is malformed")
            if (not named or users != [grant["nc_uid"]] or groups
                    or config.get("host") != grant["host"] or config.get("root") != grant["root"]
                    or mount_binding.storage_kind(mount.get("storage")) != grant["backend"]
                    or mount.get("authentication_type") != "password::password"
                    or not mount_binding._true(config.get("secure"))):
                raise Conflict("target mount identity/configuration changed")
            continue
        # A rebuild with the same visible name for this subject (or for all
        # users) is ambiguous.  Never delete it under the old grant.
        if named and (not users or grant["nc_uid"] in users or groups):
            raise Conflict("another 我的实验文件 mount exists for the pinned subject")
    if target_seen > 1:
        raise Conflict("duplicate target mount ids")
    return "present" if target_seen else "absent"


def _retired_evidence(evidence):
    if evidence is None:
        return None
    if not isinstance(evidence, dict):
        return None
    required = ("deployment_present", "service_present", "auth_secret_present", "pods_holding_claim")
    if any(key not in evidence for key in required):
        return None
    if set(evidence) - set(required):
        return None
    if any(evidence[key] is not False for key in required[:3]):
        return None
    if type(evidence["pods_holding_claim"]) is not int or evidence["pods_holding_claim"] != 0:
        return None
    return evidence


def _purge_snapshot_credentials(state):
    """Retire old password/verifier material after the exchange is offboarded.

    Plan/manifest snapshots remain for audit, but old auth and controller
    credentials must not be usable to re-authorize a revoked generation.
    """
    removed = 0
    for path in sorted((Path(state) / "snapshots").glob("*/")):
        for name in ("auth.json", "nextcloud-credential.json"):
            item = path / name
            if item.exists():
                item.unlink()
                removed += 1
    active_credential = Path(state) / "nextcloud-credential.json"
    if active_credential.exists():
        active_credential.unlink()
        removed += 1
    return removed


def revoke(state, generation, mount_id, adapters, ctl, *, full_account=False,
           delays=(0.25, 1, 3), timeout=8.0, poll=0.1, sleep=time.sleep,
           old_credential=None, purge_old_credentials=False):
    """Revoke one pinned exchange grant and retire its DAV service.

    The sequence is: mark the controller plan revoked, (only when full_account
    is true) disable the bound Nextcloud account and prove old sessions fail,
    publish the disabled DAV auth, prove the actual ready DAV replicas reject
    the old credential, remove exactly the pinned Nextcloud mount, retire the
    DAV Deployment/Service/auth Secret, and confirm no Pod still holds the
    claim.  The mount is never removed before old DAV credentials are denied.

    Re-running the same grant resumes the journal.  A changed identity,
    volume, generation, mount id, control flag or mount name raises Conflict
    without touching the new object.  Failure never re-enables a credential.
    """
    state = Path(state)
    if type(full_account) is not bool:
        raise Conflict("full_account must be a boolean")
    if type(purge_old_credentials) is not bool:
        raise Conflict("purge_old_credentials must be a boolean")
    if timeout <= 0 or poll <= 0:
        raise Conflict("timeout and poll must be positive")
    plan = _load_plan(state)
    grant = _build_grant(plan, generation, mount_id, full_account)
    _mount_binding_check(state, plan, grant)

    lock_path = state / ".exchange-revoke.lock"
    journal = _journal_path(state, grant)
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Conflict("another revocation is holding the exchange lock") from None
        plan = _load_plan(state)
        _plan_matches(plan, grant)
        _mount_binding_check(state, plan, grant)
        job = _load_or_create_job(journal, grant)
        if job.get("phase") == "complete" and plan.get("mode") == "active":
            raise Conflict("completed revocation is stale against an active reauthorization")

        def record(phase, step=None, error=None):
            job["phase"] = phase
            if step is not None:
                job["pending_step"] = step
            if error is not None:
                job["last_error"] = error
            _persist(journal, job)

        def confirmed(step):
            if step not in job["confirmed"]:
                job["confirmed"].append(step)

        def ensure_plan():
            current = _load_plan(state)
            _plan_matches(current, grant)
            return current

        def current_mount():
            return _mount_state(adapters.list_mounts(timeout=timeout), grant)

        def current_retired():
            return _retired_evidence(adapters.confirm_dav_retired(grant, timeout=timeout))

        def wait_retired():
            return _wait(
                lambda remaining: _retired_evidence(
                    adapters.confirm_dav_retired(grant, timeout=remaining)
                ), timeout, poll, sleep)

        def purge_credentials():
            if (state / "nextcloud-credential.json").exists():
                raise Conflict("active Nextcloud credential remains after retirement")
            if purge_old_credentials:
                job["credential_snapshots_purged"] = _purge_snapshot_credentials(state)
            confirmed("credentials_cleared")

        def account_if_required():
            if not full_account:
                return
            if "account_disabled" in job["confirmed"]:
                return
            record("pending", "account_disable")
            adapters.disable_account(grant["nc_uid"], timeout=timeout)
            observed = _wait(
                lambda remaining: _check_account_evidence(
                    adapters.confirm_account_disabled(grant["nc_uid"], timeout=remaining)
                ), timeout, poll, sleep)
            if not _check_account_evidence(observed):
                raise Conflict("account disable was not confirmed")
            confirmed("account_disabled")

        def finish_if_retired(current_plan):
            if current_plan.get("mode") != "revoked":
                return None
            try:
                mount_now = current_mount()
                retired_now = current_retired()
            except Conflict:
                raise
            except Exception:
                return None
            if mount_now != "absent" or not _retired_evidence(retired_now):
                return None
            _load_auth(state, grant)
            if (state / "nextcloud-credential.json").exists():
                raise Conflict("active Nextcloud credential remains after retirement")
            account_if_required()
            purge_credentials()
            confirmed("mount_removed")
            confirmed("dav_retired")
            record("complete", "done")
            return job

        # A completed event is replayed from its journal and current read-only
        # state.  Old controller credentials may already have been purged; no
        # publish, delete or retire call and no old-secret requirement is made.
        if job.get("phase") == "complete":
            if plan.get("mode") != "revoked":
                raise Conflict("completed revocation is not in the revoked state")
            _load_auth(state, grant)
            if (state / "nextcloud-credential.json").exists():
                raise Conflict("active Nextcloud credential exists on a completed revocation")
            if current_mount() != "absent":
                raise Conflict("mount still present or replaced on a completed revocation")
            try:
                retired = wait_retired()
            except Exception:
                retired = None
            if not _retired_evidence(retired):
                raise Conflict("completed DAV retirement cannot be confirmed from current state")
            if purge_old_credentials:
                purge_credentials()
            return job

        # If DAV is already truly retired, an incomplete job can finish from
        # current state without old credentials: no Service/Pod can accept them.
        # This covers both a lost retirement receipt and a crash after purge.
        finished = finish_if_retired(plan)
        if finished is not None:
            return finished
        old = None

        for delay in (0, *delays):
            if delay:
                sleep(delay)
            job["attempts"] = int(job.get("attempts", 0)) + 1
            record("pending", "plan")
            try:
                current = ensure_plan()
                if current.get("mode") == "active":
                    ctl.revoke_state(state)
                current = ensure_plan()
                if current.get("mode") != "revoked" or current.get("enabled") is not False:
                    raise Conflict("plan did not become revoked at the next generation")
                auth = _load_auth(state, grant)
                if (state / "nextcloud-credential.json").exists():
                    raise Conflict("active Nextcloud credential still exists after revoke")

                finished = finish_if_retired(current)
                if finished is not None:
                    return finished
                if old is None:
                    old = _load_old_credential(state, grant, old_credential)

                if full_account:
                    record("pending", "account_disable")
                    if old is None:
                        raise Conflict("old session evidence lacks the old credential")
                    adapters.disable_account(grant["nc_uid"], timeout=timeout)
                    account = _wait(
                        lambda remaining: _check_account_evidence(
                            adapters.confirm_account_disabled(grant["nc_uid"], timeout=remaining)
                        ), timeout, poll, sleep)
                    account_ok = _check_account_evidence(account)
                    if not account_ok:
                        raise Conflict("account disable was not confirmed")
                    confirmed("account_disabled")
                else:
                    account = None

                record("pending", "auth_disable")
                adapters.publish_disabled(auth, timeout=timeout)
                evidence = _wait(
                    lambda remaining: _check_disabled_evidence(
                        adapters.confirm_disabled(auth, old, timeout=remaining), auth
                    ), timeout, poll, sleep)
                if not _check_disabled_evidence(evidence, auth):
                    raise Conflict("disabled DAV service was not confirmed")
                confirmed("auth_disabled")

                record("pending", "mount_remove")
                mount_state = _mount_state(adapters.list_mounts(timeout=timeout), grant)
                if mount_state == "present":
                    adapters.delete_mount(grant["mount_id"], timeout=timeout)
                def absent(remaining):
                    state_now = _mount_state(adapters.list_mounts(timeout=remaining), grant)
                    if state_now == "conflict":
                        raise Conflict("mount state changed during removal")
                    return True if state_now == "absent" else None
                _wait(absent, timeout, poll, sleep)
                confirmed("mount_removed")

                record("pending", "dav_retire")
                adapters.retire_dav(grant, timeout=timeout)
                retired = _wait(
                    lambda remaining: _retired_evidence(
                        adapters.confirm_dav_retired(grant, timeout=remaining)
                    ), timeout, poll, sleep)
                if not _retired_evidence(retired):
                    raise Conflict("DAV retirement was not confirmed")
                confirmed("dav_retired")

                record("pending", "credential_cleanup")
                if (state / "nextcloud-credential.json").exists():
                    raise Conflict("active Nextcloud credential remains after retirement")
                if purge_old_credentials:
                    job["credential_snapshots_purged"] = _purge_snapshot_credentials(state)
                confirmed("credentials_cleared")
                record("complete", "done")
                return job
            except Conflict:
                record("conflict", job.get("pending_step"), "identity/volume/mount conflict")
                raise
            except Exception as exc:
                job["last_error"] = str(exc)[-300:]
                record("retry", job.get("pending_step"))
        record("attention", job.get("pending_step"), "bounded retry loop exhausted")
        raise RevokeIncomplete(
            "Cloud revocation incomplete; inspect %s and resume the same grant" % journal
        ) from None
