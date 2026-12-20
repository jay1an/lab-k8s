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
import time
import urllib.parse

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


def apply_mount(occ, state):
    state, plan = _load_state(state)
    if plan.get("mode") != "active" or not plan.get("enabled"):
        raise OccError("plan is not active")
    nc = plan.get("nextcloud") or {}
    if nc.get("name") != MOUNT_NAME:
        raise OccError("Nextcloud mount name is not 我的实验文件")
    user = _user(plan)
    existing = _find_for_user(_global_mounts(occ), MOUNT_NAME, user)
    if existing:
        raise OccError("external mount 我的实验文件 already exists; verify or remove it explicitly")
    credential = _credential(state, plan["generation"])
    backend = nc.get("nextcloud_backend") or "dav"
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
    try:
        occ(args)
    except Exception:
        if scoped:
            try:
                _scope_revoke(occ, plan)
            except Exception:
                pass
        raise
    mount = _find_for_user(_global_mounts(occ), MOUNT_NAME, user)
    if not mount:
        raise OccError("created external mount was not found")
    mount_id = str(mount["mount_id"])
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
    if plan.get("mode") == "revoked":
        # Revocation verification is removal of the user-visible mount.
        mount = _find_for_user(_global_mounts(occ), MOUNT_NAME, _user(plan))
        if mount:
            raise OccError("revoked exchange mount is still present")
        if ((plan.get("nextcloud") or {}).get("nextcloud_backend") or "dav") == SCOPED_BACKEND:
            if _pinned_scope(plan, occ):
                raise OccError("revoked exchange DAV scope is still present")
        return {"ok": True, "mode": "revoked", "mount_present": False}
    user = _user(plan)
    backend = (plan.get("nextcloud") or {}).get("nextcloud_backend") or "dav"
    mounts = _global_mounts(occ)
    matches = [m for m in mounts if (m.get("mount_point") or "").strip("/") == MOUNT_NAME
               and (m.get("applicable_users") or []) == [user]]
    if len(matches) != 1:
        raise OccError("exchange mount must appear exactly once")
    mount = matches[0]
    if mount.get("applicable_users") != [user]:
        raise OccError("exchange mount must be applicable to exactly its bound Nextcloud user")
    if mount.get("applicable_groups") not in ([], None):
        raise OccError("exchange mount must not be applicable to groups")
    if mount.get("authentication_type") != "password::password":
        raise OccError("exchange mount must use server-held Basic credentials")
    if "DAV" not in str(mount.get("storage", "")):
        raise OccError("exchange mount must use the Nextcloud DAV storage backend")
    if backend == SCOPED_BACKEND and "LabExchangeDav" not in str(mount.get("storage", "")):
        raise OccError("exchange mount must use the scoped LabExchangeDav storage backend")
    if backend != SCOPED_BACKEND and "LabExchangeDav" in str(mount.get("storage", "")):
        raise OccError("non-single exchange mount unexpectedly uses the scoped backend")
    if backend == SCOPED_BACKEND and len(_pinned_scope(plan, occ)) != 1:
        raise OccError("exchange mount must have exactly one pinned app scope")
    config = mount.get("configuration") or {}
    if config.get("host") != plan["nextcloud"]["host"] or config.get("root") != plan["nextcloud"]["root"]:
        raise OccError("exchange mount host/root do not match the plan")
    if _scalar(config.get("secure")) not in ("1", "true", "yes"):
        raise OccError("exchange mount must use HTTPS")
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
    backend = (plan.get("nextcloud") or {}).get("nextcloud_backend") or "dav"
    mount = _find_for_user(_global_mounts(occ), MOUNT_NAME, _user(plan))
    if not mount:
        if backend == SCOPED_BACKEND:
            _scope_revoke(occ, plan)
        return {"ok": True, "mount_present": False, "removed": False}
    occ(["files_external:delete", str(mount["mount_id"]), "--yes"])
    if backend == SCOPED_BACKEND:
        _scope_revoke(occ, plan)
    if _find_for_user(_global_mounts(occ), MOUNT_NAME, _user(plan)):
        raise OccError("exchange mount is still present after delete")
    return {"ok": True, "mount_present": False, "removed": True}


def main(argv=None):
    ap = argparse.ArgumentParser(description="W4 R50 Nextcloud files_external exchange tool")
    ap.add_argument("--php", required=True)
    ap.add_argument("--occ", required=True)
    ap.add_argument("--cwd")
    sub = ap.add_subparsers(dest="command", required=True)
    for command in ("apply", "verify", "refresh", "remove"):
        p = sub.add_parser(command)
        p.add_argument("--state", required=True)
    args = ap.parse_args(argv)
    occ = subprocess_occ(args.php, args.occ, args.cwd)
    funcs = {"apply": apply_mount, "verify": verify_mount, "refresh": refresh_mount, "remove": remove_mount}
    try:
        result = funcs[args.command](occ, args.state)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
