#!/usr/bin/env python3
"""Trusted Nextcloud mount binding recorded only after a successful create.

The binding joins the controller plan generation, identity/volume, actual OCC
mount id and the real storage class.  Removal code must not infer ownership
from a visible mount name alone.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import secrets

SCHEMA = "w4.r50.nextcloud-mount.v1"
MOUNT_NAME = "我的实验文件"
SCOPED_BACKEND = "lab-exchange-dav"
NORMAL_BACKEND = "dav"
BINDING_FILE = "nextcloud-mount.json"
TRUSTED_KEYS = {"binding", "exchange", "namespace"}
MOUNT_ID_RE = re.compile(r"^[1-9][0-9]*$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
BINDING_KEYS = {
    "schema", "mount_name", "mount_id", "user", "storage_id", "namespace",
    "plan_generation", "binding_generation", "backend", "host", "root",
    "applicable_users", "applicable_groups", "authentication_type", "storage",
    "secure", "single_account", "single_artifact_sha256", "trusted",
    "trusted_sha256",
}


class BindingError(ValueError):
    pass


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def _sha256_bytes(value):
    return hashlib.sha256(value).hexdigest()


def backend_for_plan(plan):
    nc = plan.get("nextcloud") if isinstance(plan, dict) else None
    if not isinstance(nc, dict):
        raise BindingError("plan nextcloud section is missing")
    backend = nc.get("nextcloud_backend") or NORMAL_BACKEND
    if backend not in (NORMAL_BACKEND, SCOPED_BACKEND):
        raise BindingError("unsupported Nextcloud backend %r" % (backend,))
    return backend


def storage_kind(storage):
    if not isinstance(storage, str):
        return "other"
    value = storage.strip().lstrip("\\")
    if value == "OCA\\LabExchangeDav\\Storage\\ExchangeDAV":
        return SCOPED_BACKEND
    if value in ("OC\\Files\\Storage\\DAV", "OCA\\Files_External\\Storage\\DAV"):
        return NORMAL_BACKEND
    return "other"


def _true(value):
    if value is True:
        return True
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False


def _trusted(plan):
    try:
        value = {
            "binding": plan["binding"],
            "exchange": plan["exchange"],
            "namespace": plan["namespace"],
        }
    except (KeyError, TypeError):
        raise BindingError("plan identity/volume is incomplete") from None
    if set(value) != TRUSTED_KEYS:
        raise BindingError("trusted plan record is incomplete")
    return value


def _trusted_sha(value):
    return _sha256_bytes(_canonical(value))


def single_artifact_sha256(state):
    path = pathlib.Path(state) / "single-account.json"
    if not path.exists():
        return None
    return _sha256_bytes(path.read_bytes())


def single_artifact_record(state, plan):
    path = pathlib.Path(state) / "single-account.json"
    try:
        artifact = json.loads(path.read_text())
    except Exception as exc:
        raise BindingError("single-account trusted record is unreadable: %s" % exc) from None
    if not isinstance(artifact, dict):
        raise BindingError("single-account trusted record is not an object")
    checks = (
        ("expected_binding", artifact.get("expected_binding"), plan.get("binding")),
        ("expected_exchange", artifact.get("expected_exchange"), plan.get("exchange")),
        ("namespace", artifact.get("namespace"), plan.get("namespace")),
        ("storage_id", artifact.get("storage_id"), plan.get("storage_id")),
        ("nc_uid", artifact.get("nc_uid"), (plan.get("binding") or {}).get("nc_uid")),
        ("image", artifact.get("image"), (plan.get("service") or {}).get("image")),
        ("image_test_only", artifact.get("image_test_only"), False),
        ("nextcloud_backend", artifact.get("nextcloud_backend"), backend_for_plan(plan)),
        ("nextcloud_host", artifact.get("nextcloud_host"), (plan.get("nextcloud") or {}).get("host")),
        ("nextcloud_root", artifact.get("nextcloud_root"), (plan.get("nextcloud") or {}).get("root")),
    )
    for name, actual, expected in checks:
        if actual != expected:
            raise BindingError("single-account trusted record %s differs from the plan" % name)
    return artifact


def _mount_id(value):
    if isinstance(value, bool):
        raise BindingError("mount id is not an integer/string")
    raw = str(value)
    if not MOUNT_ID_RE.fullmatch(raw):
        raise BindingError("mount id is not positive")
    return raw


def _user_list(value, name):
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise BindingError("%s is not a string list" % name)
    return value


def validate(binding):
    if not isinstance(binding, dict) or set(binding) != BINDING_KEYS:
        raise BindingError("mount binding fields are missing or unknown")
    if binding.get("schema") != SCHEMA or binding.get("mount_name") != MOUNT_NAME:
        raise BindingError("mount binding schema/name is unexpected")
    _mount_id(binding.get("mount_id"))
    user = binding.get("user")
    if not isinstance(user, str) or not user:
        raise BindingError("mount binding user is invalid")
    sid = binding.get("storage_id")
    if not isinstance(sid, str) or not re.fullmatch(r"[0-9a-f]{32}", sid):
        raise BindingError("mount binding storage_id is invalid")
    if not isinstance(binding.get("namespace"), str) or not binding["namespace"]:
        raise BindingError("mount binding namespace is invalid")
    for key in ("plan_generation", "binding_generation"):
        if type(binding.get(key)) is not int or binding[key] <= 0:
            raise BindingError("mount binding %s is invalid" % key)
    if binding["plan_generation"] != binding["binding_generation"]:
        raise BindingError("mount binding plan/identity generation differ")
    backend = binding.get("backend")
    if backend not in (NORMAL_BACKEND, SCOPED_BACKEND):
        raise BindingError("mount binding backend is invalid")
    for key in ("host", "root"):
        if not isinstance(binding.get(key), str) or not binding[key]:
            raise BindingError("mount binding %s is invalid" % key)
    users = _user_list(binding.get("applicable_users"), "applicable_users")
    groups = _user_list(binding.get("applicable_groups"), "applicable_groups")
    if users != [user] or groups:
        raise BindingError("mount binding must be exclusive to one user without groups")
    if binding.get("authentication_type") != "password::password":
        raise BindingError("mount binding authentication type is not held by the server")
    if storage_kind(binding.get("storage")) != backend:
        raise BindingError("mount binding storage type does not match the backend")
    if binding.get("secure") is not True:
        raise BindingError("mount binding must be HTTPS verified")
    if type(binding.get("single_account")) is not bool:
        raise BindingError("mount binding single_account is not a boolean")
    if binding["single_account"]:
        if not isinstance(binding.get("single_artifact_sha256"), str) or not HEX64_RE.fullmatch(binding["single_artifact_sha256"]):
            raise BindingError("mount binding single artifact digest is invalid")
    elif binding.get("single_artifact_sha256") is not None:
        raise BindingError("mount binding unexpected single artifact digest")
    trusted = binding.get("trusted")
    if not isinstance(trusted, dict) or set(trusted) != TRUSTED_KEYS:
        raise BindingError("mount binding trusted record is invalid")
    trusted_binding = trusted.get("binding")
    trusted_exchange = trusted.get("exchange")
    if not isinstance(trusted_binding, dict) or not isinstance(trusted_exchange, dict):
        raise BindingError("mount binding trusted identity/volume is invalid")
    if trusted_binding.get("enabled") is not True:
        raise BindingError("mount binding trusted identity is not enabled")
    if trusted_binding.get("nc_uid") != user:
        raise BindingError("mount binding trusted user differs")
    if trusted_binding.get("storage_id") != sid or trusted_exchange.get("storage_id") != sid:
        raise BindingError("mount binding trusted storage_id differs")
    if trusted.get("namespace") != binding["namespace"]:
        raise BindingError("mount binding trusted namespace differs")
    if binding.get("trusted_sha256") != _trusted_sha(trusted):
        raise BindingError("mount binding trusted record digest differs")
    return binding


def load(state):
    path = pathlib.Path(state) / BINDING_FILE
    if not path.exists():
        return None
    try:
        binding = json.loads(path.read_text())
    except Exception as exc:
        raise BindingError("mount binding is unreadable: %s" % exc) from None
    return validate(binding)


def write(state, binding):
    validate(binding)
    path = pathlib.Path(state) / BINDING_FILE
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_name(path.name + ".tmp-" + secrets.token_hex(8))
    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps(binding, indent=2, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temp), str(path))
    except Exception:
        try:
            os.unlink(str(temp))
        except FileNotFoundError:
            pass
        raise


def build(state, plan, mount, *, allow_revoked=False):
    mode = plan.get("mode")
    if mode == "active":
        if plan.get("enabled") is not True:
            raise BindingError("mount binding active plan is not enabled")
        if plan.get("generation") != (plan.get("binding") or {}).get("generation"):
            raise BindingError("active plan generation differs from binding generation")
        plan_generation = plan["generation"]
    elif mode == "revoked" and allow_revoked:
        if plan.get("enabled") is not False:
            raise BindingError("mount binding revoked plan is enabled")
        if plan.get("generation") != (plan.get("binding") or {}).get("generation", 0) + 1:
            raise BindingError("revoked plan generation differs from the mount binding's prior generation")
        plan_generation = plan["binding"]["generation"]
    else:
        raise BindingError("mount binding can only be recorded for an active plan")
    backend = backend_for_plan(plan)
    if mount.get("mount_point", "").strip("/") != MOUNT_NAME:
        raise BindingError("created mount name differs")
    if mount.get("applicable_users") != [plan["binding"]["nc_uid"]] or (mount.get("applicable_groups") or []):
        raise BindingError("created mount is not exclusive to the bound user")
    if mount.get("authentication_type") != "password::password":
        raise BindingError("created mount authentication type is unexpected")
    if storage_kind(mount.get("storage")) != backend:
        raise BindingError("created mount storage type differs from the planned backend")
    config = mount.get("configuration") or {}
    if config.get("host") != plan["nextcloud"]["host"] or config.get("root") != plan["nextcloud"]["root"]:
        raise BindingError("created mount host/root differs")
    if not _true(config.get("secure")):
        raise BindingError("created mount is not HTTPS")
    trusted = _trusted(plan)
    single = plan.get("single_account") is True
    artifact = single_artifact_sha256(state) if single else None
    if single and artifact is None:
        raise BindingError("single-account trusted artifact is missing")
    if single:
        single_artifact_record(state, plan)
    binding = {
        "schema": SCHEMA,
        "mount_name": MOUNT_NAME,
        "mount_id": _mount_id(mount["mount_id"]),
        "user": plan["binding"]["nc_uid"],
        "storage_id": plan["storage_id"],
        "namespace": plan["namespace"],
        "plan_generation": plan_generation,
        "binding_generation": plan["binding"]["generation"],
        "backend": backend,
        "host": plan["nextcloud"]["host"],
        "root": plan["nextcloud"]["root"],
        "applicable_users": list(mount["applicable_users"]),
        "applicable_groups": list(mount.get("applicable_groups") or []),
        "authentication_type": mount["authentication_type"],
        "storage": mount["storage"],
        "secure": True,
        "single_account": single,
        "single_artifact_sha256": artifact,
        "trusted": trusted,
        "trusted_sha256": _trusted_sha(trusted),
    }
    return validate(binding)


def plan_matches(state, plan, binding):
    validate(binding)
    try:
        trusted = _trusted(plan)
    except BindingError:
        raise
    if trusted != binding["trusted"]:
        raise BindingError("mount binding trusted identity/volume differs from the plan")
    if trusted.get("binding", {}).get("nc_uid") != binding["user"]:
        raise BindingError("mount binding user differs from the plan")
    if plan.get("storage_id") != binding["storage_id"]:
        raise BindingError("mount binding storage_id differs from the plan")
    if plan.get("namespace") != binding["namespace"]:
        raise BindingError("mount binding namespace differs from the plan")
    if backend_for_plan(plan) != binding["backend"]:
        raise BindingError("mount binding backend differs from the plan")
    nc = plan.get("nextcloud") or {}
    if nc.get("host") != binding["host"] or nc.get("root") != binding["root"]:
        raise BindingError("mount binding host/root differs from the plan")
    if (plan.get("single_account") is True) != binding["single_account"]:
        raise BindingError("mount binding single-account mode differs from the plan")
    mode = plan.get("mode")
    if mode == "active":
        if plan.get("enabled") is not True:
            raise BindingError("active plan is not enabled")
        if plan.get("generation") != binding["plan_generation"] or binding["plan_generation"] != binding["binding_generation"]:
            raise BindingError("active plan generation differs from the mount binding")
    elif mode == "revoked":
        if plan.get("enabled") is not False:
            raise BindingError("revoked plan is enabled")
        if plan.get("generation") != binding["binding_generation"] + 1:
            raise BindingError("revoked plan generation differs from the mount binding's prior generation")
    else:
        raise BindingError("plan has no mount authorization mode")
    if binding["single_account"]:
        current = single_artifact_sha256(state)
        if current != binding["single_artifact_sha256"]:
            raise BindingError("single-account trusted record digest differs")
        single_artifact_record(state, plan)
    return binding


def mount_matches(mount, binding):
    if not isinstance(mount, dict):
        return False
    try:
        if _mount_id(mount.get("mount_id")) != binding["mount_id"]:
            return False
    except BindingError:
        return False
    if (mount.get("mount_point") or "").strip("/") != MOUNT_NAME:
        return False
    if mount.get("applicable_users") != [binding["user"]]:
        return False
    if mount.get("applicable_groups") not in ([], None):
        return False
    if mount.get("authentication_type") != "password::password":
        return False
    if storage_kind(mount.get("storage")) != binding["backend"]:
        return False
    config = mount.get("configuration") or {}
    if config.get("host") != binding["host"] or config.get("root") != binding["root"]:
        return False
    return _true(config.get("secure"))


def mount_affects_user(mount, user):
    if not isinstance(mount, dict):
        raise BindingError("Nextcloud mount record is not an object")
    users = mount.get("applicable_users")
    groups = mount.get("applicable_groups")
    if users is None:
        users = []
    if groups is None:
        groups = []
    if not isinstance(users, list) or not isinstance(groups, list):
        raise BindingError("Nextcloud mount users/groups are not lists")
    if any(not isinstance(item, str) for item in users) or any(not isinstance(item, str) for item in groups):
        raise BindingError("Nextcloud mount users/groups contain non-strings")
    # A group mount cannot be proven not to apply to this user without a
    # membership lookup; treat any group as potentially affecting them.
    return not users or user in users or bool(groups)


def named_affects_user(mounts, name, user):
    result = []
    for mount in mounts:
        if not isinstance(mount, dict):
            raise BindingError("Nextcloud mount record is not an object")
        point = mount.get("mount_point")
        if not isinstance(point, str):
            raise BindingError("Nextcloud mount point is not a string")
        if point.strip("/") == name and mount_affects_user(mount, user):
            result.append(mount)
    return result


def any_affecting_user(mounts, user, *, exclude_mount_id=None):
    result = []
    for mount in mounts:
        if not isinstance(mount, dict):
            raise BindingError("Nextcloud mount record is not an object")
        if exclude_mount_id is not None:
            try:
                if str(mount.get("mount_id")) == str(exclude_mount_id):
                    continue
            except Exception:
                pass
        if mount_affects_user(mount, user):
            result.append(mount)
    return result
