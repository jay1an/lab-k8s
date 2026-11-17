"""Strict request/response model for the provisioning executor.

Callers may only state *what* they want (identity + quota). They can never state
paths, POSIX IDs, project IDs, PVC names or namespaces: those are allocated and
owned by the storage side.
"""
import ipaddress
import json
import re
import uuid

TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{7,63}")
USERNAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62})")
REQUEST_FIELDS = {"task_id", "coder_user_id", "username", "quota_mib"}
MAX_BODY = 4096
QUOTA_CEILING_MIB = 1048576  # first-phase ceiling: 1 TiB per home


class RequestError(ValueError):
    """Invalid caller input; maps to HTTP 400 without internal detail."""


def decoder(value):
    """JSON body decoder that rejects duplicate fields and non-finite numbers."""
    from .compat import storage
    if isinstance(value, bytes):
        if len(value) > MAX_BODY:
            raise RequestError("request body too large")
        value = value.decode("utf-8", "strict")
    return storage.strict_json(value)


def canonical_uuid(value):
    if not isinstance(value, str):
        raise RequestError("coder_user_id must be a canonical UUID string")
    try:
        identifier = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        raise RequestError("coder_user_id must be a canonical UUID string") from None
    if identifier.int == 0 or str(identifier) != value:
        raise RequestError("coder_user_id must be a nonzero canonical UUID")
    return value


def id32(coder_user_id):
    return uuid.UUID(coder_user_id).hex


def namespace_for(coder_user_id):
    """ADR-002: coder-u-<full canonical UUID>."""
    return "coder-u-" + canonical_uuid(coder_user_id)


def claim_for(coder_user_id):
    return "home-" + id32(coder_user_id)


def task_id(value):
    if not isinstance(value, str) or not TASK_ID.fullmatch(value):
        raise RequestError("task_id must be 8-64 characters of [A-Za-z0-9_-]")
    return value


def username(value):
    """Display only. Never used to build a path, claim or identity.

    Coder usernames are matched case-insensitively at login but stored as typed,
    so an existing account may legitimately be ``Alice`` or ``a.b``. The storage
    side must not reject an otherwise valid account over display casing.

    ``None`` means the task carried no username (older W2 task shape); the
    executor then reports no mount_path instead of inventing a display name.
    """
    if value is None:
        return None
    if not isinstance(value, str) or not USERNAME.fullmatch(value):
        raise RequestError("username must be a display name of at most 63 characters")
    return value


def quota_mib(value, minimum=1):
    if type(value) is not int or not minimum <= value <= QUOTA_CEILING_MIB:
        raise RequestError("quota_mib is outside the accepted range")
    return value


def provision_request(body, minimum_quota_mib=1):
    if not isinstance(body, dict) or not set(body) <= REQUEST_FIELDS | {"operation", "previous_quota_bytes"}:
        raise RequestError("request fields are invalid")
    if not {"task_id", "coder_user_id", "username", "quota_mib"} <= set(body):
        raise RequestError("request must contain task_id, coder_user_id, username, quota_mib")
    request = {
        "task_id": task_id(body["task_id"]),
        "coder_user_id": canonical_uuid(body["coder_user_id"]),
        "username": username(body["username"]),
        "quota_mib": quota_mib(body["quota_mib"], minimum_quota_mib),
        "operation": body.get("operation", "provision"),
    }
    if request["operation"] not in ("provision", "resize"):
        raise RequestError("operation must be provision or resize")
    if request["operation"] == "resize":
        if body.get("previous_quota_bytes") is None:
            raise RequestError("resize requires previous_quota_bytes")
        request["previous_quota_mib"] = quota_mib_from_bytes(body["previous_quota_bytes"])
    elif body.get("previous_quota_bytes") is not None:
        raise RequestError("provision does not accept previous_quota_bytes")
    return request


def quota_limit_value(value):
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 1024:
        raise RequestError("homeGib must be an integer between 1 and 1024")
    return value


def parse_body(raw):
    try:
        return decoder(raw)
    except UnicodeDecodeError:
        raise RequestError("request body must be UTF-8 JSON") from None
    except json.JSONDecodeError:
        raise RequestError("request body must be JSON") from None


def address(value, label):
    try:
        return str(ipaddress.IPv4Address(value))
    except (ipaddress.AddressValueError, ValueError):
        raise RequestError(label + " must be a canonical IPv4 address") from None


MIB = 1024 * 1024


def quota_mib_from_bytes(value):
    """Internal allocation granularity is MiB; reject byte counts that are not."""
    if type(value) is not int or value <= 0 or value % MIB:
        raise RequestError("quota_bytes must be a positive multiple of 1048576")
    return value // MIB


def replace_quota(document, user_id, quota_mib):
    import copy
    clone = copy.deepcopy(document)
    clone["users"][user_id]["quota_mib"] = quota_mib
    return clone


def result_document(user, task):
    """Stable response shared by the API and CLI; no caller-supplied paths leak."""
    binding = user.get("binding") or {}
    return {
        "task_id": task["taskId"],
        "coder_user_id": task["coderUserId"],
        "state": task["state"],
        "used_bytes": task.get("used_bytes"),
        "namespace_ready": True,
        "home_ready": task["state"] == "READY",
        "home": {
            "ready": task["state"] == "READY",
            "uid": user["uid"],
            "gid": user["uid"],
            "project_id": user["project_id"],
            "quota_mib": user["quota_mib"],
            "inode_limit": user["inodeLimit"],
            "mount_path": ("/home/" + task["username"]) if task.get("username") else None,
            "namespace": binding.get("namespace"),
            "claim": binding.get("claim"),
            "volume": binding.get("volume"),
            "reclaim_policy": "Retain",
        },
        "export": user.get("export") or {},
        "hard_limit_bytes": user["quota_mib"] * MIB,
        "enforce": user.get("enforce", "project-quota"),
        "error": task.get("error"),
        "attempts": task.get("attempts", 0),
        "updated_at": task.get("updatedAt"),
    }
