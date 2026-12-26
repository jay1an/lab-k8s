#!/usr/bin/env python3
"""Apply and verify the per-person "我的实验文件" external DAV mount.

This tool uses the configured Nextcloud OCC binary. It never logs the
controller-side credential; the password is passed to the controlled Nextcloud
OCC process on the server side. The plan contains only a credential reference.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import mount_binding

MOUNT_NAME = "我的实验文件"
SCOPED_BACKEND = "lab-exchange-dav"


class OccError(RuntimeError):
    pass


def subprocess_occ(php, occ, cwd=None):
    def run(args):
        result = subprocess.run(
            [php, occ, *args], capture_output=True, text=True, cwd=cwd, check=False
        )
        if result.returncode != 0:
            raise OccError("Nextcloud OCC operation failed (%s): %s" %
                           (result.returncode, result.stderr[-500:].strip()))
        return result
    return run


def _json(result):
    return json.loads(result.stdout)


def _find_for_user(mounts, name, user):
    for mount in mounts:
        if ((mount.get("mount_point") or "").strip("/") == name
                and (mount.get("applicable_users") or []) == [user]):
            return mount
    return None


def _global_mounts(occ):
    return _json(occ(["files_external:list", "--output=json"]))


def _named_for_user(mounts, user):
    try:
        return mount_binding.named_affects_user(mounts, MOUNT_NAME, user)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None


def _mounts_by_id(mounts, mount_id):
    if not isinstance(mounts, list):
        raise OccError("Nextcloud mount list is not a list")
    found = []
    for mount in mounts:
        if not isinstance(mount, dict) or mount.get("mount_id") is None:
            raise OccError("Nextcloud mount record is malformed")
        if str(mount["mount_id"]) == str(mount_id):
            found.append(mount)
    return found


def _binding(state, plan, *, required=False, allow_revoked=True):
    try:
        binding = mount_binding.load(state)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None
    if binding is None:
        if required or plan.get("single_account") is True:
            raise OccError("trusted Nextcloud mount binding is missing; verify and adopt it explicitly")
        return None
    try:
        mount_binding.plan_matches(state, plan, binding)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None
    if not allow_revoked and plan.get("mode") != "active":
        raise OccError("mount binding is not being used for an active plan")
    return binding


def _any_affecting_user(mounts, user):
    try:
        return mount_binding.any_affecting_user(mounts, user)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None


def _maybe_revoke_scope(occ, plan, user, remaining_mounts):
    """Revoke the old app scope only when no remaining mount can still own it."""
    if plan.get("nextcloud", {}).get("nextcloud_backend") != SCOPED_BACKEND:
        return False
    if _any_affecting_user(remaining_mounts, user):
        return False
    if not _pinned_scope(plan, occ):
        return False
    _scope_revoke(occ, plan)
    return True


def _scopes(occ):
    return _json(occ(["lab_exchange_dav:list"]))


def _pinned_scope(plan, occ):
    user = _user(plan)
    host = urllib.parse.urlsplit(plan["nextcloud"]["host"])
    expected_host = host.netloc + host.path
    expected_root = plan["nextcloud"]["root"].rstrip("/") + "/"
    matches = [
        scope for scope in _scopes(occ)
        if scope.get("user") == user
        and scope.get("host") == expected_host
        and scope.get("root") == expected_root
    ]
    return matches


def _options(mount):
    return mount.get("options") or {}


def _scalar(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return value.strip().lower()
    return value


def _expect_option(mount, key, value):
    if _scalar(_options(mount).get(key)) != value:
        raise OccError("external mount option %s must be %s" % (key, value))


def _load_state(state):
    state = pathlib.Path(state)
    plan = json.loads((state / "plan.json").read_text())
    return state, plan


def _credential(state, generation):
    raw = json.loads((pathlib.Path(state) / "nextcloud-credential.json").read_text())
    if raw.get("generation") != generation:
        raise OccError("credential generation does not match plan")
    if not raw.get("username") or not raw.get("password"):
        raise OccError("controller credential is incomplete")
    return raw


def _user(plan):
    return plan["binding"]["nc_uid"]


def _mount_path(plan):
    return "/" + _user(plan) + "/files/" + MOUNT_NAME


def _scan(occ, plan):
    occ(["files:scan", "--path=" + _mount_path(plan)])


def _scope_allow(occ, plan):
    nc = plan["nextcloud"]
    occ([
        "lab_exchange_dav:allow",
        "--user=" + _user(plan),
        "--host-url=" + nc["host"],
        "--root=" + nc["root"],
    ])


def _scope_revoke(occ, plan):
    nc = plan["nextcloud"]
    occ([
        "lab_exchange_dav:revoke",
        "--user=" + _user(plan),
        "--host-url=" + nc["host"],
        "--root=" + nc["root"],
    ])


def has_mount(occ, user):
    """Check the exact external mount name without reading any files."""
    return bool(_named_for_user(_global_mounts(occ), user))


def has_scope(occ, user):
    """Detect a left-over grant even if its original receipt is unavailable."""
    return any(scope["user"] == user for scope in _scopes(occ))


def ensure_scope(occ, state):
    _, plan = _load_state(state)
    if plan.get("mode") != "active" or not plan.get("enabled"):
        raise OccError("inactive plan")
    if not _pinned_scope(plan, occ):
        _scope_allow(occ, plan)


def close_scope(occ, state):
    """Close a partially installed or already removed mount's exact scope."""
    _, plan = _load_state(state)
    if has_mount(occ, _user(plan)):
        raise OccError("the original mount is still present")
    if _pinned_scope(plan, occ):
        _scope_revoke(occ, plan)
    if has_mount(occ, _user(plan)) or _pinned_scope(plan, occ):
        raise OccError("incomplete scope withdrawal")


def apply_mount(occ, state):
    state, plan = _load_state(state)
    if plan.get("mode") != "active" or not plan.get("enabled"):
        raise OccError("plan is not active")
    nc = plan.get("nextcloud") or {}
    if nc.get("name") != MOUNT_NAME:
        raise OccError("Nextcloud mount name is not 我的实验文件")
    user = _user(plan)
    try:
        backend = mount_binding.backend_for_plan(plan)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None
    scoped = backend == SCOPED_BACKEND
    host = nc.get("host")
    root = nc.get("root")
    if not host or root != "/" + plan["storage_id"]:
        raise OccError("plan host/root do not match the fixed exchange root")
    if nc.get("secure") is not True or nc.get("tls_verify") is not True:
        raise OccError("TLS verification must remain enabled")
    if scoped:
        if nc.get("local_access") != "targeted":
            raise OccError("scoped Nextcloud backend requires targeted local-access plan")
    if plan.get("single_account") is True:
        try:
            mount_binding.single_artifact_record(state, plan)
        except mount_binding.BindingError as exc:
            raise OccError(str(exc)) from None

    mounts = _global_mounts(occ)
    if _named_for_user(mounts, user):
        raise OccError("external mount 我的实验文件 already exists; verify or remove it explicitly")
    try:
        previous_binding = mount_binding.load(state)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None
    if previous_binding is not None and _mounts_by_id(mounts, previous_binding["mount_id"]):
        raise OccError("the previously bound exchange mount still exists; verify or remove it explicitly")

    credential = _credential(state, plan["generation"])
    if scoped:
        _scope_allow(occ, plan)
    args = [
        "files_external:create", MOUNT_NAME, backend, "password::password",
        "--applicable-user=" + user,
        "--config", "host=" + host,
        "--config", "root=" + root,
        "--config", "secure=true",
        "--config", "user=" + credential["username"],
        "--config", "password=" + credential["password"],
    ]
    # Do not print or persist this command: the password is an intentional
    # transient argument to the controlled server-side OCC process.
    create_error = None
    try:
        occ(args)
    except Exception as exc:
        create_error = exc
    current = _global_mounts(occ)
    named = _named_for_user(current, user)
    if create_error is not None:
        if len(named) == 1:
            try:
                binding = mount_binding.build(state, plan, named[0])
            except mount_binding.BindingError as exc:
                raise OccError("created mount was not safe to bind: %s" % exc) from None
            mount = named[0]
        else:
            _maybe_revoke_scope(occ, plan, user, current)
            raise create_error
    else:
        if len(named) != 1:
            raise OccError("created external mount was not uniquely found")
        mount = named[0]
        try:
            binding = mount_binding.build(state, plan, mount)
        except mount_binding.BindingError as exc:
            raise OccError("created mount was not safe to bind: %s" % exc) from None
    mount_id = str(mount["mount_id"])
    try:
        mount_binding.write(state, binding)
    except Exception as exc:
        # Do not leave an untracked mount behind if the trusted binding cannot
        # be persisted.  The ID was just read back from our unique creation.
        try:
            occ(["files_external:delete", mount_id, "--yes"])
            after = _global_mounts(occ)
            _maybe_revoke_scope(occ, plan, user, after)
        except Exception:
            pass
        raise OccError("could not persist the trusted mount binding: %s" % exc) from None
    occ(["files_external:option", mount_id, "readonly", "false"])
    occ(["files_external:option", mount_id, "enable_sharing", "false"])
    occ(["files_external:option", mount_id, "filesystem_check_changes", "1"])
    _scan(occ, plan)
    verify_mount(occ, state)
    return {"ok": True, "mount": MOUNT_NAME, "user": user, "mount_id": mount_id,
            "backend": backend, "host": host, "root": root}


def verify_mount(occ, state):
    state, plan = _load_state(state)
    if plan.get("mode") not in ("active", "revoked"):
        raise OccError("plan has no Nextcloud mount state")
    user = _user(plan)
    try:
        backend = mount_binding.backend_for_plan(plan)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None
    binding = _binding(state, plan)
    mounts = _global_mounts(occ)
    if plan.get("mode") == "revoked":
        if binding is not None:
            if _mounts_by_id(mounts, binding["mount_id"]):
                raise OccError("revoked exchange mount is still present")
        if _named_for_user(mounts, user):
            raise OccError("revoked exchange mount name is still present for the bound user")
        if backend == SCOPED_BACKEND:
            if _pinned_scope(plan, occ) and not _any_affecting_user(mounts, user):
                raise OccError("revoked exchange DAV scope is still present")
        return {"ok": True, "mode": "revoked", "mount_present": False}
    matches = _named_for_user(mounts, user)
    if len(matches) != 1:
        raise OccError("exchange mount must appear exactly once for its bound user")
    mount = matches[0]
    if mount.get("applicable_users") != [user]:
        raise OccError("exchange mount must be applicable to exactly its bound Nextcloud user")
    if mount.get("applicable_groups") not in ([], None):
        raise OccError("exchange mount must not be applicable to groups")
    if mount.get("authentication_type") != "password::password":
        raise OccError("exchange mount must use server-held Basic credentials")
    if mount_binding.storage_kind(mount.get("storage")) != backend:
        raise OccError("exchange mount storage type does not match the planned backend")
    if binding is not None and not mount_binding.mount_matches(mount, binding):
        raise OccError("exchange mount does not match the trusted mount binding")
    if binding is not None and (mount.get("mount_point") or "").strip("/") != MOUNT_NAME:
        raise OccError("exchange mount name does not match the trusted mount binding")
    config = mount.get("configuration") or {}
    if config.get("host") != plan["nextcloud"]["host"] or config.get("root") != plan["nextcloud"]["root"]:
        raise OccError("exchange mount host/root do not match the plan")
    if not mount_binding._true(config.get("secure")):
        raise OccError("exchange mount must use HTTPS")
    if backend == SCOPED_BACKEND and len(_pinned_scope(plan, occ)) != 1:
        raise OccError("exchange mount must have exactly one pinned app scope")
    _expect_option(mount, "readonly", "false")
    _expect_option(mount, "enable_sharing", "false")
    if _scalar(_options(mount).get("filesystem_check_changes")) != "1":
        raise OccError("exchange mount must re-check filesystem changes")
    return {"ok": True, "mode": "active", "mount_present": True,
            "mount_id": str(mount["mount_id"]), "user": user,
            "host": config.get("host"), "root": config.get("root")}


def refresh_mount(occ, state):
    state, plan = _load_state(state)
    if plan.get("mode") != "active":
        raise OccError("refresh requires an active exchange plan")
    started = time.monotonic()
    _scan(occ, plan)
    return {"ok": True, "elapsed_seconds": round(time.monotonic() - started, 3),
            "mount": MOUNT_NAME, "user": _user(plan)}


def remove_mount(occ, state):
    state, plan = _load_state(state)
    try:
        binding = mount_binding.load(state)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None
    if binding is None:
        raise OccError("trusted Nextcloud mount binding is missing; verify and adopt before removal")
    try:
        mount_binding.plan_matches(state, plan, binding)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None
    user = binding["user"]
    mounts = _global_mounts(occ)
    target = _mounts_by_id(mounts, binding["mount_id"])
    named = _named_for_user(mounts, user)
    if len(target) > 1:
        raise OccError("duplicate mount ids in Nextcloud readback")
    if target:
        if (len(named) != 1
                or str(named[0].get("mount_id")) != binding["mount_id"]
                or not mount_binding.mount_matches(named[0], binding)):
            raise OccError("the bound exchange mount is not a unique exact match; inspect before removal")
        current = target[0]
    else:
        if named:
            raise OccError("a same-name exchange mount with another id exists for the bound user; inspect before removal")
        current = None
    removed = False
    if current is not None:
        try:
            occ(["files_external:delete", binding["mount_id"], "--yes"])
        except Exception as exc:
            after = _global_mounts(occ)
            if _mounts_by_id(after, binding["mount_id"]) or _named_for_user(after, user):
                raise exc
            removed = True
        else:
            after = _global_mounts(occ)
            if _mounts_by_id(after, binding["mount_id"]) or _named_for_user(after, user):
                raise OccError("exchange mount changed during delete; refusing to revoke its scope")
            removed = True
    else:
        after = mounts
        if _named_for_user(after, user):
            raise OccError("a same-name exchange mount exists for the bound user; inspect before cleanup")
    scope_revoked = _maybe_revoke_scope(occ, plan, user, after)
    return {"ok": True, "mount_present": False, "removed": removed,
            "scope_revoked": scope_revoked, "mount_id": binding["mount_id"]}


def adopt_mount(occ, state, mount_id):
    """Record a trusted binding for an already-created mount after explicit readback.

    This is the fail-closed migration path for a state created before mount
    bindings existed.  It never deletes or revokes anything.
    """
    state, plan = _load_state(state)
    if plan.get("mode") not in ("active", "revoked"):
        raise OccError("plan has no adoptable Nextcloud mount state")
    try:
        existing = mount_binding.load(state)
    except mount_binding.BindingError as exc:
        raise OccError(str(exc)) from None
    if existing is not None:
        try:
            mount_binding.plan_matches(state, plan, existing)
        except mount_binding.BindingError as exc:
            raise OccError(str(exc)) from None
        if str(existing["mount_id"]) != str(mount_id):
            raise OccError("a different trusted mount binding already exists")
        return {"ok": True, "adopted": False, "mount_id": existing["mount_id"]}
    user = _user(plan)
    mounts = _global_mounts(occ)
    target = _mounts_by_id(mounts, mount_id)
    named = _named_for_user(mounts, user)
    if len(target) != 1 or len(named) != 1 or str(named[0].get("mount_id")) != str(mount_id):
        raise OccError("mount id is not the unique exact exchange mount for the bound user")
    try:
        binding = mount_binding.build(state, plan, target[0], allow_revoked=True)
    except mount_binding.BindingError as exc:
        raise OccError("readback is not a safe trusted binding: %s" % exc) from None
    try:
        mount_binding.write(state, binding)
    except Exception as exc:
        raise OccError("could not persist the trusted mount binding: %s" % exc) from None
    return {"ok": True, "adopted": True, "mount_id": binding["mount_id"],
            "backend": binding["backend"], "host": binding["host"], "root": binding["root"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="W4 R50 Nextcloud files_external exchange tool")
    ap.add_argument("--php", required=True)
    ap.add_argument("--occ", required=True)
    ap.add_argument("--cwd")
    sub = ap.add_subparsers(dest="command", required=True)
    for command in ("apply", "verify", "refresh", "remove"):
        p = sub.add_parser(command)
        p.add_argument("--state", required=True)
    adopt = sub.add_parser("adopt")
    adopt.add_argument("--state", required=True)
    adopt.add_argument("--mount-id", required=True)
    args = ap.parse_args(argv)
    occ = subprocess_occ(args.php, args.occ, args.cwd)
    funcs = {"apply": apply_mount, "verify": verify_mount, "refresh": refresh_mount,
             "remove": remove_mount}
    try:
        if args.command == "adopt":
            result = adopt_mount(occ, args.state, args.mount_id)
        else:
            result = funcs[args.command](occ, args.state)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
