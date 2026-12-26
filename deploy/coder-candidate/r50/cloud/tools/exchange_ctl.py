#!/usr/bin/env python3
"""Server-side planning, credential issuance, verification, revocation and rollback.

The tool is deliberately default-off. It never applies Kubernetes objects and
never writes a plaintext credential into a manifest. Credential material is
kept only in a mode-0600 controller-side file for the Nextcloud files_external
apply step; the DAV service receives only the SHA-256 hash.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import pathlib
import re
import secrets
import shlex
import shutil
import subprocess
import sys
from datetime import datetime, timezone

try:
    import yaml
except Exception as exc:  # pragma: no cover - dependency check is part of test-local.sh
    raise SystemExit("PyYAML is required for manifest rendering: %s" % exc)

SCHEMA = "w4.r50.exchange.plan.v1"
SINGLE_SCHEMA = "w4.r50.exchange.single-account.v1"
MOUNT_NAME = "我的实验文件"
CAPACITY = 10737418240
STORAGE_ID_RE = re.compile(r"^[0-9a-f]{32}$")
CODER_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
NC_UID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
BINDING_KEYS = {"storage_id", "coder_uuid", "nc_uid", "posix_uid", "enabled", "generation"}
EXCHANGE_KEYS = {
    "storage_id", "claim", "posix_uid", "capacity_bytes", "generation",
    "phase", "pvc_uid", "volume_handle",
}
DAV_IMAGE_RE = re.compile(r"^lab\.local/lab-exchange-dav@sha256:[0-9a-f]{64}$")
TEST_DAV_IMAGE = "lab.local/lab-exchange-dav@sha256:" + "b" * 64
SINGLE_PRODUCTION_IMAGE = (
    "lab.local/lab-exchange-dav@sha256:"
    "5224fcd3e2c496df7c6b013942bef7f88811903644d3baac0649e53380685bed"
)
# The formal pilot LimitRange minimum is cpu 100m and memory 128Mi.  DAV
# requests sit at that minimum with its controlled ephemeral-storage request;
# the limits remain the approved ceiling.
PILOT_LIMITRANGE_MIN = {"cpu": "100m", "memory": "128Mi"}
DAV_RESOURCE_REQUESTS = {**PILOT_LIMITRANGE_MIN, "ephemeral-storage": "64Mi"}
DAV_RESOURCE_LIMITS = {"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"}
COMPUTE_NODE_SELECTOR = {"lab.example/role": "compute"}
CLOUD_DNS_PEER = {
    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "kube-system"}},
    "podSelector": {"matchLabels": {"k8s-app": "kube-dns"}},
}
CLOUD_DNS_PORTS = [
    {"protocol": "UDP", "port": 53},
    {"protocol": "TCP", "port": 53},
]
OPTION_KEYS = {
    "enabled", "tls_verify", "enable_sharing", "readonly", "filesystem_check_changes",
    "cloud_namespace", "cloud_pod_labels", "image", "image_test_only", "tls_secret", "auth_secret",
    "expected_fstype", "expected_source", "test_nextcloud_base_url",
}
MANIFEST_NAMES = (
    "deployment.yaml", "service.yaml", "networkpolicy-dav.yaml", "networkpolicy-cloud.yaml",
)


class ConfigError(ValueError):
    pass


def _require_bool(value, name):
    if type(value) is not bool:
        raise ConfigError("%s must be a JSON boolean, not %r" % (name, type(value).__name__))
    return value


def _string(value, name, *, empty_ok=False):
    if not isinstance(value, str) or (not empty_ok and not value.strip()):
        raise ConfigError("%s must be a non-empty string" % name)
    return value


def _secret_name(value, name):
    value = _string(value, name)
    if not re.fullmatch(r"[a-z0-9]([-a-z0-9.]*[a-z0-9])?", value) or len(value) > 253:
        raise ConfigError("%s is not a Kubernetes object name" % name)
    return value


def load_fixtures(path):
    raw = json.loads(pathlib.Path(path).read_text())
    if not isinstance(raw, list) or len(raw) < 2:
        raise ConfigError("fixture must contain the two synthetic exchange users")
    return raw


def select_fixture(fixtures, storage_id):
    for entry in fixtures:
        if entry.get("binding", {}).get("storage_id") == storage_id:
            return validate_fixture(entry)
    raise ConfigError("storage_id is not present in the fixture")


def validate_fixture(entry):
    if not isinstance(entry, dict):
        raise ConfigError("fixture entry must be an object")
    binding = copy.deepcopy(entry.get("binding"))
    if not isinstance(binding, dict):
        raise ConfigError("fixture binding is missing")
    if not STORAGE_ID_RE.fullmatch(str(binding.get("storage_id", ""))):
        raise ConfigError("binding.storage_id must be 32 lowercase hex characters")
    if not CODER_UUID_RE.fullmatch(str(binding.get("coder_uuid", ""))):
        raise ConfigError("binding.coder_uuid must be a canonical lowercase UUID")
    if not NC_UID_RE.fullmatch(str(binding.get("nc_uid", ""))):
        raise ConfigError("binding.nc_uid is invalid")
    if type(binding.get("enabled")) is not bool:
        raise ConfigError("binding.enabled must be a JSON boolean")
    if type(binding.get("generation")) is not int or binding["generation"] < 1:
        raise ConfigError("binding.generation must be a positive integer")
    if type(binding.get("posix_uid")) is not int or not 1000 <= binding["posix_uid"] <= 2147483646:
        raise ConfigError("binding.posix_uid must be in 1000..2147483646")
    ns = entry.get("namespace")
    expected_ns = "coder-u-" + binding["coder_uuid"]
    if ns != expected_ns:
        raise ConfigError("namespace must be coder-u-<coder_uuid>")
    ready = entry.get("ready", {}).get("exchange")
    if not isinstance(ready, dict):
        raise ConfigError("ready.exchange is missing")
    expected = {
        "storage_id": binding["storage_id"],
        "claim": "exchange-" + binding["storage_id"],
        "posix_uid": binding["posix_uid"],
        "capacity_bytes": CAPACITY,
        "generation": binding["generation"],
        "phase": "ready",
    }
    for key, value in expected.items():
        if ready.get(key) != value:
            raise ConfigError("ready.exchange.%s must equal %r" % (key, value))
    if not isinstance(ready.get("pvc_uid"), str) or not ready["pvc_uid"]:
        raise ConfigError("ready.exchange.pvc_uid is required for an active service")
    if not isinstance(ready.get("volume_handle"), str) or not ready["volume_handle"]:
        raise ConfigError("ready.exchange.volume_handle is required for an active service")
    return {"binding": binding, "namespace": ns, "exchange": ready}


def load_single_record(path):
    """Load exactly one controlled ready record (not a two-user fixture)."""
    try:
        raw = json.loads(pathlib.Path(path).read_text())
    except Exception as exc:
        raise ConfigError("single-account record is unreadable: %s" % exc)
    if isinstance(raw, list):
        if len(raw) != 1:
            raise ConfigError("single-account record must contain exactly one ready record")
        entry = raw[0]
    elif isinstance(raw, dict):
        entry = raw
    else:
        raise ConfigError("single-account record must be one JSON object")
    if not isinstance(entry, dict) or entry.get("mode") not in (None, "ready"):
        raise ConfigError("single-account record must be a ready record, not a revoked plan")
    if "revocation" in entry:
        raise ConfigError("single-account record must not carry a revocation plan")
    fixture = validate_fixture(entry)
    if fixture["binding"].get("enabled") is not True:
        raise ConfigError("single-account record must bind an enabled identity")
    return fixture


def load_expected_binding(path):
    """Load the independent expected identity, namespace and trusted volume anchor."""
    try:
        raw = json.loads(pathlib.Path(path).read_text())
    except Exception as exc:
        raise ConfigError("expected binding is unreadable: %s" % exc)
    if not isinstance(raw, dict):
        raise ConfigError("expected binding must be one JSON object")
    if "binding" in raw:
        binding = raw["binding"]
        namespace = raw.get("namespace")
        exchange = raw.get("exchange")
        if exchange is None and isinstance(raw.get("ready"), dict):
            exchange = raw["ready"].get("exchange")
    else:
        binding = {key: raw.get(key) for key in BINDING_KEYS if key in raw}
        namespace = raw.get("namespace")
        exchange = raw.get("exchange")
        if exchange is None and isinstance(raw.get("ready"), dict):
            exchange = raw["ready"].get("exchange")
    if not isinstance(binding, dict) or set(binding) != BINDING_KEYS:
        raise ConfigError("expected binding must contain exactly the six binding fields")
    if not isinstance(namespace, str) or not namespace:
        raise ConfigError("expected binding requires an explicit namespace")
    if not isinstance(exchange, dict) or set(exchange) != EXCHANGE_KEYS:
        raise ConfigError("expected binding requires the full trusted ready exchange/volume record")
    fixture = validate_fixture({"binding": binding, "namespace": namespace, "ready": {"exchange": exchange}})
    if fixture["binding"].get("enabled") is not True:
        raise ConfigError("expected binding must be enabled")
    return fixture


def _match_single(record, expected):
    if record["binding"] != expected["binding"]:
        raise ConfigError("single-account record binding does not match the independent expected binding")
    if record["namespace"] != expected["namespace"]:
        raise ConfigError("single-account record namespace does not match the expected namespace")
    if record["exchange"] != expected["exchange"]:
        raise ConfigError("single-account record volume/generation does not match the expected trusted volume")
    return record


def single_options(options_path):
    options = load_options(options_path)
    if options["enabled"] is not True:
        raise ConfigError("single-account render requires options.enabled=true")
    if options.get("image_test_only") is not False:
        raise ConfigError("single-account render refuses image_test_only test options")
    if options.get("test_nextcloud_base_url"):
        raise ConfigError("single-account render refuses test_nextcloud_base_url")
    if options.get("image") == TEST_DAV_IMAGE:
        raise ConfigError("single-account render refuses the synthetic test image")
    if options.get("image") != SINGLE_PRODUCTION_IMAGE:
        raise ConfigError("single-account render requires the fixed production image digest")
    return options


def _single_commands(state, record_path, expected_path, plan):
    tools = pathlib.Path(__file__).resolve().parent
    state = pathlib.Path(state).resolve()
    record = pathlib.Path(record_path).resolve()
    expected = pathlib.Path(expected_path).resolve()
    py = "python3 -IB "
    ctl = str(tools / "exchange_ctl.py")
    nc = str(tools / "nextcloud_external.py")
    app = str(tools.parent / "nextcloud" / "apps" / "lab_exchange_dav")
    q = shlex.quote
    return {
        "verify_single": py + q(ctl) + " verify-single --state " + q(str(state)) +
                         " --record " + q(str(record)) + " --expected-binding " + q(str(expected)),
        "nextcloud_app_install": "install " + q(app) + " as <NEXTCLOUD_ROOT>/apps/lab_exchange_dav, then " +
                                 "occ app:enable lab_exchange_dav",
        "nextcloud_app_enable": "occ app:enable lab_exchange_dav",
        "nextcloud_scope_allow": "occ lab_exchange_dav:allow --user=" + q(plan["binding"]["nc_uid"]) +
                                 " --host-url=" + q(plan["nextcloud"]["host"]) +
                                 " --root=" + q(plan["nextcloud"]["root"]),
        "nextcloud_scope_revoke": "occ lab_exchange_dav:revoke --user=" + q(plan["binding"]["nc_uid"]) +
                                  " --host-url=" + q(plan["nextcloud"]["host"]) +
                                  " --root=" + q(plan["nextcloud"]["root"]),
        "nextcloud_apply": py + q(nc) + " --php <NEXTCLOUD_PHP> --occ <NEXTCLOUD_OCC> apply --state " + q(str(state)),
        "nextcloud_verify": py + q(nc) + " --php <NEXTCLOUD_PHP> --occ <NEXTCLOUD_OCC> verify --state " + q(str(state)),
        "nextcloud_remove": py + q(nc) + " --php <NEXTCLOUD_PHP> --occ <NEXTCLOUD_OCC> remove --state " + q(str(state)),
        "nextcloud_adopt": py + q(nc) + " --php <NEXTCLOUD_PHP> --occ <NEXTCLOUD_OCC> adopt --state " + q(str(state)) + " --mount-id <ACTUAL_MOUNT_ID>",
        "revoke": py + q(ctl) + " revoke --state " + q(str(state)),
    }


def _single_artifact(state, plan, expected, options, record_path, expected_path):
    return {
        "schema": SINGLE_SCHEMA,
        "mode": plan["mode"],
        "single_account": True,
        "storage_id": plan["storage_id"],
        "nc_uid": plan["binding"]["nc_uid"],
        "namespace": plan["namespace"],
        "generation": expected["binding"]["generation"],
        "expected_binding": expected["binding"],
        "expected_exchange": expected["exchange"],
        "image": options["image"],
        "image_test_only": False,
        "nextcloud_backend": plan["nextcloud"].get("nextcloud_backend"),
        "nextcloud_host": plan["nextcloud"]["host"],
        "nextcloud_root": plan["nextcloud"]["root"],
        "commands": _single_commands(state, record_path, expected_path, plan),
    }


def load_options(path):
    raw = {}
    if path:
        raw = json.loads(pathlib.Path(path).read_text())
        if not isinstance(raw, dict):
            raise ConfigError("options must be a JSON object")
        unknown = sorted(set(raw) - OPTION_KEYS)
        if unknown:
            raise ConfigError("unknown option(s): " + ", ".join(unknown))
    enabled = _require_bool(raw.get("enabled", False), "enabled")
    tls_verify = _require_bool(raw.get("tls_verify", True), "tls_verify")
    enable_sharing = _require_bool(raw.get("enable_sharing", False), "enable_sharing")
    readonly = _require_bool(raw.get("readonly", False), "readonly")
    check = raw.get("filesystem_check_changes", 1)
    if type(check) is not int or check not in (0, 1, 2):
        raise ConfigError("filesystem_check_changes must be an integer 0, 1 or 2")
    if enabled and not tls_verify:
        raise ConfigError("explicit tls_verify=true is required for an enabled exchange")
    if enabled and enable_sharing:
        raise ConfigError("enable_sharing=true is not allowed")
    if enabled and readonly:
        raise ConfigError("readonly=true is not allowed for the two-way exchange")
    cloud_namespace = _string(raw.get("cloud_namespace", "lab-cloud"), "cloud_namespace")
    pod_labels = raw.get("cloud_pod_labels")
    if enabled:
        if not isinstance(pod_labels, dict) or not pod_labels:
            raise ConfigError("verified cloud_pod_labels are required when enabled")
        if any(not isinstance(k, str) or not isinstance(v, str) or not k or not v for k, v in pod_labels.items()):
            raise ConfigError("cloud_pod_labels must map strings to strings")
        if pod_labels.get("app") != "nextcloud":
            raise ConfigError("cloud_pod_labels must target the configured app=nextcloud")
    else:
        pod_labels = pod_labels or {}
    image = raw.get("image")
    image_test_only = _require_bool(raw.get("image_test_only", False), "image_test_only")
    if enabled:
        image = _string(image, "image")
        if not DAV_IMAGE_RE.fullmatch(image):
            raise ConfigError("image must be lab.local/lab-exchange-dav@sha256:<64 lowercase hex>")
        if image == TEST_DAV_IMAGE and not image_test_only:
            raise ConfigError("the synthetic 64-b test image requires image_test_only=true")
        if image_test_only and image != TEST_DAV_IMAGE:
            raise ConfigError("image_test_only=true is only allowed for the synthetic 64-b test image")
    elif image_test_only:
        if image != TEST_DAV_IMAGE:
            raise ConfigError("image_test_only=true requires the synthetic test image")
    options = {
        "enabled": enabled,
        "tls_verify": tls_verify,
        "enable_sharing": enable_sharing,
        "readonly": readonly,
        "filesystem_check_changes": check,
        "cloud_namespace": cloud_namespace,
        "cloud_pod_labels": pod_labels,
        "image": image,
        "image_test_only": image_test_only,
    }
    # Secret names are filled from the binding below. Keep explicit values if supplied.
    if raw.get("tls_secret") is not None:
        options["tls_secret"] = _secret_name(raw["tls_secret"], "tls_secret")
    if raw.get("auth_secret") is not None:
        options["auth_secret"] = _secret_name(raw["auth_secret"], "auth_secret")
    options["expected_fstype"] = _string(raw.get("expected_fstype", ""), "expected_fstype", empty_ok=True)
    options["expected_source"] = _string(raw.get("expected_source", ""), "expected_source", empty_ok=True)
    test_base = raw.get("test_nextcloud_base_url")
    if test_base is not None:
        if os.environ.get("W4_EXCHANGE_TEST_MODE") != "1":
            raise ConfigError("test_nextcloud_base_url requires W4_EXCHANGE_TEST_MODE=1")
        _string(test_base, "test_nextcloud_base_url")
        if not test_base.startswith("https://127.0.0.1:"):
            raise ConfigError("test_nextcloud_base_url must be a loopback HTTPS URL")
        if options["enabled"] is False:
            raise ConfigError("test_nextcloud_base_url is only for an enabled local fixture")
    options["test_nextcloud_base_url"] = test_base
    return options


def _token():
    return secrets.token_hex(32)


def _hash(password):
    return hashlib.sha256(password.encode()).hexdigest()


def _write_private(path, text):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = path.with_name(path.name + ".tmp-" + secrets.token_hex(8))
    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temp), str(path))
    except Exception:
        try:
            os.unlink(str(temp))
        except FileNotFoundError:
            pass
        raise


def _canonical_base(storage_id, namespace, nc_uid):
    return "https://exchange-dav-%s.%s.svc:8443/%s" % (storage_id, namespace, nc_uid)


def _service_spec(fixture, options, names, generation):
    binding = fixture["binding"]
    exchange = fixture["exchange"]
    sid = binding["storage_id"]
    uid = binding["posix_uid"]
    expected_fstype = options.get("expected_fstype") or "nfs4"
    expected_source = options.get("expected_source") or exchange["volume_handle"]
    if expected_fstype != "nfs4":
        raise ConfigError("expected_fstype must be nfs4 for the Longhorn RWX exchange volume")
    if expected_source != exchange["volume_handle"]:
        raise ConfigError("expected_source must be the bound exchange volume_handle")
    labels = {"app": "lab-exchange-dav", "lab.example/storage-id": sid}
    pod_labels = dict(labels, **{"lab.example/exchange-generation": str(generation)})
    annotations = {"lab.example/exchange-generation": str(generation)}
    if options.get("image_test_only"):
        annotations["lab.example/image-test-only"] = "true"
    args = [
        "--listen=:8443", "--data-dir=/data",
        "--auth-file=/run/exchange/auth/auth.json",
        "--tls-cert=/run/exchange/tls/tls.crt",
        "--tls-key=/run/exchange/tls/tls.key",
        "--expected-uid=%d" % uid,
        "--expected-fstype=" + expected_fstype,
        "--expected-source=" + expected_source,
    ]
    deployment = {
        "apiVersion": "apps/v1", "kind": "Deployment",
        "metadata": {
            "name": "exchange-dav-" + sid, "namespace": fixture["namespace"],
            "labels": dict(labels, **{"lab.example/managed": "exchange-dav"}),
            "annotations": dict(annotations),
        },
        "spec": {
            "replicas": 1,
            "strategy": {"type": "Recreate"},
            "selector": {"matchLabels": labels},
            "template": {
                "metadata": {"labels": pod_labels, "annotations": dict(annotations)},
                "spec": {
                    "automountServiceAccountToken": False,
                    "enableServiceLinks": False,
                    "nodeSelector": dict(COMPUTE_NODE_SELECTOR),
                    "securityContext": {
                        "runAsNonRoot": True, "runAsUser": uid, "runAsGroup": uid,
                        "fsGroup": uid, "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "containers": [{
                        "name": "dav",
                        "image": options["image"],
                        "imagePullPolicy": "IfNotPresent",
                        "args": args,
                        "ports": [{"name": "https", "containerPort": 8443, "protocol": "TCP"}],
                        "resources": {
                            "requests": dict(DAV_RESOURCE_REQUESTS),
                            "limits": dict(DAV_RESOURCE_LIMITS),
                        },
                        "securityContext": {
                            "privileged": False, "allowPrivilegeEscalation": False,
                            "readOnlyRootFilesystem": True, "runAsNonRoot": True,
                            "capabilities": {"drop": ["ALL"]},
                        },
                        "readinessProbe": {
                            "httpGet": {"scheme": "HTTPS", "path": "/readyz", "port": 8443},
                            "periodSeconds": 10, "timeoutSeconds": 2, "failureThreshold": 3,
                        },
                        "livenessProbe": {
                            "httpGet": {"scheme": "HTTPS", "path": "/livez", "port": 8443},
                            "periodSeconds": 20, "timeoutSeconds": 2, "failureThreshold": 3,
                        },
                        "volumeMounts": [
                            {"name": "exchange", "mountPath": "/data", "subPath": "files"},
                            {"name": "auth", "mountPath": "/run/exchange/auth", "readOnly": True},
                            {"name": "tls", "mountPath": "/run/exchange/tls", "readOnly": True},
                        ],
                    }],
                    "volumes": [
                        {"name": "exchange", "persistentVolumeClaim": {"claimName": exchange["claim"]}},
                        {"name": "auth", "secret": {"secretName": names["auth_secret"]}},
                        {"name": "tls", "secret": {"secretName": names["tls_secret"]}},
                    ],
                    "terminationGracePeriodSeconds": 5,
                },
            },
        },
    }
    return deployment, *service_network(sid, fixture["namespace"], options)


def service_network(sid, namespace, options):
    """Both server modes accept only Nextcloud and expose no public port."""
    labels = {"app": "lab-exchange-dav", "lab.example/storage-id": sid}
    service = {
        "apiVersion": "v1", "kind": "Service",
        "metadata": {"name": "exchange-dav-" + sid, "namespace": namespace, "labels": labels},
        "spec": {
            "type": "ClusterIP",
            "selector": labels,
            "ports": [{"name": "https", "protocol": "TCP", "port": 8443, "targetPort": 8443}],
        },
    }
    dav_policy = {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": "exchange-dav-allow-cloud-" + sid, "namespace": namespace},
        "spec": {
            "podSelector": {"matchLabels": labels},
            "policyTypes": ["Ingress", "Egress"],
            "ingress": [{
                "from": [{
                    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": options["cloud_namespace"]}},
                    "podSelector": {"matchLabels": options["cloud_pod_labels"]},
                }],
                "ports": [{"protocol": "TCP", "port": 8443}],
            }],
            # No egress rule: the DAV service needs no outbound connection. The
            # response traffic is stateful and is allowed for the ingress flow.
            "egress": [],
        },
    }
    cloud_policy = {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": "exchange-dav-allow-" + sid, "namespace": options["cloud_namespace"]},
        "spec": {
            "podSelector": {"matchLabels": options["cloud_pod_labels"]},
            "policyTypes": ["Egress"],
            "egress": [{
                "to": [{
                    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": namespace}},
                    "podSelector": {"matchLabels": labels},
                }],
                "ports": [{"protocol": "TCP", "port": 8443}],
            }, {
                "to": [{
                    "namespaceSelector": dict(CLOUD_DNS_PEER["namespaceSelector"]),
                    "podSelector": dict(CLOUD_DNS_PEER["podSelector"]),
                }],
                "ports": [dict(port) for port in CLOUD_DNS_PORTS],
            }],
        },
    }
    return service, dav_policy, cloud_policy


def _write_manifests(out, fixture, options, names, generation):
    deployment, service, dav_policy, cloud_policy = _service_spec(fixture, options, names, generation)
    manifest_dir = out / "manifests"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    for name, obj in zip(MANIFEST_NAMES, (deployment, service, dav_policy, cloud_policy)):
        (manifest_dir / name).write_text(yaml.safe_dump(obj, sort_keys=False, allow_unicode=True))


def _nextcloud_plan(fixture, options, generation, names, single=False):
    binding = fixture["binding"]
    sid = binding["storage_id"]
    canonical_base = _canonical_base(sid, fixture["namespace"], binding["nc_uid"])
    host = canonical_base
    test_only = False
    if options["test_nextcloud_base_url"]:
        host = options["test_nextcloud_base_url"].rstrip("/") + "/" + binding["nc_uid"]
        test_only = True
    root = "/" + sid
    return {
        "name": MOUNT_NAME,
        "backend": "webdav",             # R49 plan vocabulary
        "nextcloud_backend": "lab-exchange-dav" if single else "dav",
        "local_access": "targeted" if single else "legacy",
        "host": host,
        "root": root,
        "url": host + root + "/",
        "nc_uid": binding["nc_uid"],
        "credential_ref": "nextcloud-files-external:exchange-dav-%s:g%d" % (sid, generation),
        "generation": generation,
        "readonly": options["readonly"],
        "enable_sharing": options["enable_sharing"],
        "filesystem_check_changes": options["filesystem_check_changes"],
        "secure": True,
        "tls_verify": options["tls_verify"],
        "auth_mechanism": "server-held",
        "share_disabled": True,
        "client_credentials": False,
        "canonical_base_url": canonical_base,
        "test_only_loopback": test_only,
    }


def _write_active(out, fixture, options, names, generation, token, single=False):
    _write_private(out / "auth.json", json.dumps({
        "enabled": True, "nc_uid": fixture["binding"]["nc_uid"],
        "storage_id": fixture["binding"]["storage_id"], "generation": generation,
        "username": fixture["binding"]["nc_uid"], "password_sha256": _hash(token),
    }, indent=2) + "\n")
    _write_private(out / "nextcloud-credential.json", json.dumps({
        "username": fixture["binding"]["nc_uid"], "password": token, "generation": generation,
    }, indent=2) + "\n")
    _write_manifests(out, fixture, options, names, generation)
    plan = _base_plan(fixture, options, generation, single=single)
    plan.update({
        "enabled": True, "mode": "active",
        "auth": {"secret": names["auth_secret"], "path": "auth.json", "hash_only": True},
        "nextcloud": _nextcloud_plan(fixture, options, generation, names, single=single),
    })
    (out / "plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n")


def _base_plan(fixture, options, generation, single=False):
    binding = fixture["binding"]
    sid = binding["storage_id"]
    names = {
        "auth_secret": options.get("auth_secret") or ("exchange-dav-auth-" + sid),
        "tls_secret": options.get("tls_secret") or ("exchange-dav-tls-" + sid),
    }
    return {
        "schema": SCHEMA,
        "storage_id": sid,
        "namespace": fixture["namespace"],
        "binding": binding,
        "exchange": fixture["exchange"],
        "service": {
            "name": "exchange-dav-" + sid,
            "port": 8443,
            "prefix": "/" + binding["nc_uid"] + "/" + sid,
            "dav_url": "https://exchange-dav-%s.%s.svc:8443/%s/%s/" % (sid, fixture["namespace"], binding["nc_uid"], sid),
            "image": options["image"],
            "image_test_only": options["image_test_only"],
            "node_selector": dict(COMPUTE_NODE_SELECTOR),
            "single_account": single,
            "uid": binding["posix_uid"],
            "replicas": 1,
            "labels": {"app": "lab-exchange-dav", "lab.example/storage-id": sid},
            "auth_secret": names["auth_secret"],
            "tls_secret": names["tls_secret"],
            "mount": {
                "subPath": "files",
                "expected_fstype": options.get("expected_fstype") or "nfs4",
                "expected_source": options.get("expected_source") or fixture["exchange"]["volume_handle"],
            },
        },
        "cloud": {
            "namespace": options["cloud_namespace"],
            "pod_labels": options["cloud_pod_labels"],
        },
        "nextcloud": {
            "name": MOUNT_NAME,
            "backend": "webdav",
            "nextcloud_backend": "lab-exchange-dav" if single else "dav",
            "local_access": "targeted" if single else "legacy",
            "secure": True, "tls_verify": options["tls_verify"],
            "readonly": options["readonly"], "enable_sharing": options["enable_sharing"],
            "filesystem_check_changes": options["filesystem_check_changes"],
            "credential_ref": "nextcloud-files-external:exchange-dav-%s:g%d" % (sid, generation),
        },
        "generation": generation,
        "default_off": True,
        "test_only_backend": bool(options["test_nextcloud_base_url"]),
        "image_test_only": options["image_test_only"],
        "single_account": single,
    }


def render_state(fixture_path, storage_id, options_path, out):
    fixture = select_fixture(load_fixtures(fixture_path), storage_id)
    options = load_options(options_path)
    out = pathlib.Path(out)
    if out.exists() and any(out.iterdir()):
        raise ConfigError("state directory must be empty")
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    binding = fixture["binding"]
    sid = binding["storage_id"]
    names = {
        "auth_secret": options.get("auth_secret") or ("exchange-dav-auth-" + sid),
        "tls_secret": options.get("tls_secret") or ("exchange-dav-tls-" + sid),
    }
    (out / "options.json").write_text(json.dumps(options, indent=2, ensure_ascii=False) + "\n")
    if not options["enabled"]:
        plan = _base_plan(fixture, options, binding["generation"])
        plan.update({"enabled": False, "mode": "disabled", "auth": None})
        (out / "plan.json").write_text(json.dumps(plan, indent=2, ensure_ascii=False) + "\n")
        return plan
    if not binding["enabled"]:
        raise ConfigError("binding.enabled is false")
    _write_active(out, fixture, options, names, binding["generation"], _token())
    return json.loads((out / "plan.json").read_text())


def render_single(record_path, expected_path, options_path, out):
    """Render one explicitly confirmed, default-off single-account pilot state.

    This path accepts exactly one ready record plus an independent expected
    identity/namespace/volume anchor. It refuses test options, synthetic images,
    multiple users and future revoked/pending records. No second user is
    invented.
    """
    record = load_single_record(record_path)
    expected = load_expected_binding(expected_path)
    _match_single(record, expected)
    options = single_options(options_path)
    out = pathlib.Path(out)
    if out.exists() and any(out.iterdir()):
        raise ConfigError("state directory must be empty")
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    sid = record["binding"]["storage_id"]
    names = {
        "auth_secret": options.get("auth_secret") or ("exchange-dav-auth-" + sid),
        "tls_secret": options.get("tls_secret") or ("exchange-dav-tls-" + sid),
    }
    (out / "options.json").write_text(json.dumps(options, indent=2, ensure_ascii=False) + "\n")
    _write_active(out, record, options, names, record["binding"]["generation"], _token(), single=True)
    plan = json.loads((out / "plan.json").read_text())
    artifact = _single_artifact(out, plan, expected, options, record_path, expected_path)
    artifact["state"] = str(out.resolve())
    artifact["record"] = str(pathlib.Path(record_path).resolve())
    artifact["expected_binding_file"] = str(pathlib.Path(expected_path).resolve())
    _write_private(out / "single-account.json", json.dumps(artifact, indent=2, ensure_ascii=False) + "\n")
    return plan


def verify_single(state, record_path, expected_path):
    state = pathlib.Path(state)
    out = {"ok": False, "checks": [], "errors": []}

    def want(cond, message):
        if cond:
            out["checks"].append(message)
        else:
            out["errors"].append(message)

    try:
        record = load_single_record(record_path)
        expected = load_expected_binding(expected_path)
        _match_single(record, expected)
        want(True, "single ready record matches independent expected binding/volume")
    except Exception as exc:
        out["errors"].append("single input: " + str(exc))
        return out
    try:
        plan = json.loads((state / "plan.json").read_text())
        options = single_options(state / "options.json")
        artifact = json.loads((state / "single-account.json").read_text())
    except Exception as exc:
        out["errors"].append("single state unreadable: " + str(exc))
        return out
    want(plan.get("single_account") is True, "plan is single-account mode")
    want(plan.get("mode") in ("active", "revoked"), "single plan is active or revoked, not disabled")
    want(plan.get("binding") == record["binding"], "plan binding matches the ready record")
    want(plan.get("exchange") == record["exchange"], "plan exchange/volume matches the ready record")
    want(plan.get("namespace") == record["namespace"], "plan namespace matches the ready record")
    want(options.get("enabled") is True, "production options enabled")
    want(options.get("image_test_only") is False, "production image is not test-marked")
    want(not options.get("test_nextcloud_base_url"), "production options contain no loopback test base")
    want(plan.get("service", {}).get("image") == options.get("image"), "plan image equals production options image")
    want(plan.get("service", {}).get("image_test_only") is False, "plan image is production, not test-only")
    want(plan.get("nextcloud", {}).get("nextcloud_backend") == "lab-exchange-dav",
         "single plan selects the targeted Nextcloud backend")
    want(plan.get("nextcloud", {}).get("local_access") == "targeted",
         "single plan records targeted local access")
    want(artifact.get("schema") == SINGLE_SCHEMA, "single-account artifact schema")
    want(artifact.get("expected_binding") == expected["binding"], "artifact expected binding")
    want(artifact.get("expected_exchange") == expected["exchange"], "artifact expected volume")
    want(artifact.get("image") == options["image"], "artifact production image")
    want(artifact.get("image_test_only") is False, "artifact is not test-only")
    want("password" not in json.dumps(artifact), "no plaintext password in single-account artifact")
    base = verify_state(state)
    out["checks"].extend("state: " + item for item in base.get("checks", []))
    out["errors"].extend("state: " + item for item in base.get("errors", []))
    out["mode"] = plan.get("mode")
    out["generation"] = plan.get("generation")
    out["storage_id"] = plan.get("storage_id")
    out["commands"] = artifact.get("commands", {})
    out["ok"] = not out["errors"]
    return out


def _validate_manifests(out, plan, cloud_namespace, cloud_labels):
    errors = []
    expected_ns = plan["namespace"]
    expected_sid = plan["storage_id"]
    expected_claim = plan["exchange"]["claim"]
    expected_uid = plan["binding"]["posix_uid"]
    files = {name: yaml.safe_load((out / "manifests" / name).read_text()) for name in MANIFEST_NAMES}
    dep, svc, dav, cloud = (files[name] for name in MANIFEST_NAMES)
    expected_generation = str(plan.get("generation"))
    template_meta = dep.get("spec", {}).get("template", {}).get("metadata", {})
    template_labels = template_meta.get("labels") or {}
    if template_labels.get("lab.example/exchange-generation") != expected_generation:
        errors.append("Deployment pod template needs the decimal exchange-generation label")
    for key, value in plan["service"]["labels"].items():
        if template_labels.get(key) != value:
            errors.append("Deployment pod template stable label " + key)
    if template_meta.get("annotations", {}).get("lab.example/exchange-generation") != expected_generation:
        errors.append("Deployment pod template generation annotation")
    if dep.get("metadata", {}).get("annotations", {}).get("lab.example/exchange-generation") != expected_generation:
        errors.append("Deployment generation annotation")
    if dep.get("spec", {}).get("selector", {}).get("matchLabels") != plan["service"]["labels"]:
        errors.append("Deployment selector must remain the stable app/storage-id pair")
    for selector_name, selector in (
        ("Deployment selector", dep.get("spec", {}).get("selector", {}).get("matchLabels", {})),
        ("Service selector", svc.get("spec", {}).get("selector", {})),
        ("DAV NetworkPolicy selector", dav.get("spec", {}).get("podSelector", {}).get("matchLabels", {})),
    ):
        if "lab.example/exchange-generation" in selector:
            errors.append(selector_name + " must not include the exchange generation")
    if dep.get("kind") != "Deployment" or dep.get("metadata", {}).get("name") != "exchange-dav-" + expected_sid:
        errors.append("deployment name/kind")
    if dep.get("metadata", {}).get("namespace") != expected_ns:
        errors.append("deployment namespace")
    image = plan.get("service", {}).get("image")
    if not isinstance(image, str) or not DAV_IMAGE_RE.fullmatch(image):
        errors.append("Deployment image must be an immutable controlled digest")
    image_test_only = plan.get("image_test_only")
    if type(image_test_only) is not bool or plan.get("service", {}).get("image_test_only") is not image_test_only:
        errors.append("Deployment test-image marker is inconsistent")
    if image == TEST_DAV_IMAGE and image_test_only is not True:
        errors.append("synthetic 64-b image must be marked test-only")
    if image_test_only is True and image != TEST_DAV_IMAGE:
        errors.append("test-only marker is only for the synthetic 64-b image")
    if dep.get("metadata", {}).get("annotations", {}).get("lab.example/image-test-only") != ("true" if image_test_only else None):
        errors.append("Deployment image-test-only annotation mismatch")
    if template_meta.get("annotations", {}).get("lab.example/image-test-only") != ("true" if image_test_only else None):
        errors.append("Pod template image-test-only annotation mismatch")
    pod = dep.get("spec", {}).get("template", {}).get("spec", {})
    if pod.get("automountServiceAccountToken") is not False:
        errors.append("Deployment must disable automountServiceAccountToken")
    if pod.get("hostNetwork") or pod.get("hostPID") or pod.get("hostIPC"):
        errors.append("Deployment must not use host namespaces")
    if pod.get("nodeName"):
        errors.append("Deployment must use nodeSelector, not nodeName")
    if pod.get("nodeSelector") != COMPUTE_NODE_SELECTOR:
        errors.append("Deployment nodeSelector must be lab.example/role=compute")
    if pod.get("securityContext", {}).get("runAsUser") != expected_uid:
        errors.append("Deployment UID mismatch")
    containers = pod.get("containers") or []
    if len(containers) != 1:
        errors.append("exactly one DAV container is required")
    else:
        c = containers[0]
        if c.get("image") != image:
            errors.append("container image must equal the validated plan image")
        if c.get("securityContext", {}).get("privileged") is not False:
            errors.append("container privileged must be false")
        if c.get("securityContext", {}).get("readOnlyRootFilesystem") is not True:
            errors.append("root filesystem must be read-only")
        if c.get("securityContext", {}).get("allowPrivilegeEscalation") is not False:
            errors.append("allowPrivilegeEscalation must be false")
        caps = c.get("securityContext", {}).get("capabilities", {}).get("drop")
        if caps != ["ALL"]:
            errors.append("capabilities must drop ALL")
        res = c.get("resources", {})
        if res.get("requests") != DAV_RESOURCE_REQUESTS:
            errors.append("request resources mismatch")
        if res.get("limits") != DAV_RESOURCE_LIMITS:
            errors.append("limit resources mismatch")
        if c.get("ports") != [{"name": "https", "containerPort": 8443, "protocol": "TCP"}]:
            errors.append("HTTPS container port mismatch")
        readiness = c.get("readinessProbe", {}).get("httpGet", {})
        liveness = c.get("livenessProbe", {}).get("httpGet", {})
        if readiness.get("scheme") != "HTTPS" or readiness.get("path") != "/readyz" or readiness.get("port") != 8443:
            errors.append("readiness probe must use HTTPS /readyz on 8443")
        if liveness.get("scheme") != "HTTPS" or liveness.get("path") != "/livez" or liveness.get("port") != 8443:
            errors.append("liveness probe must use HTTPS /livez on 8443")
        expected_args = {
            "--listen=:8443", "--data-dir=/data",
            "--auth-file=/run/exchange/auth/auth.json",
            "--tls-cert=/run/exchange/tls/tls.crt",
            "--tls-key=/run/exchange/tls/tls.key",
            "--expected-uid=%d" % expected_uid,
            "--expected-fstype=nfs4",
            "--expected-source=" + plan["exchange"]["volume_handle"],
        }
        if not expected_args.issubset(set(c.get("args") or [])):
            errors.append("DAV args must include the mount, source, UID and generation-safe checks")
    volumes = pod.get("volumes") or []
    if len(volumes) != 3:
        errors.append("unexpected volumes")
    for volume in volumes:
        if "hostPath" in volume or "projected" in volume:
            errors.append("hostPath/projected volume is forbidden")
        if "persistentVolumeClaim" in volume and volume["persistentVolumeClaim"].get("claimName") != expected_claim:
            errors.append("only the bound exchange PVC may be mounted")
        if "secret" in volume:
            if volume["secret"].get("secretName") not in (plan["service"]["auth_secret"], plan["service"]["tls_secret"]):
                errors.append("unexpected secret volume")
        if "emptyDir" in volume:
            errors.append("exchange data must not use emptyDir")
    if pod.get("initContainers") or pod.get("ephemeralContainers"):
        errors.append("DAV pod must not add init/ephemeral mounts")
    exchange_volume = next((v.get("name") for v in volumes if "persistentVolumeClaim" in v), None)
    exchange_mounts = []
    for container in containers:
        for mount in container.get("volumeMounts") or []:
            if mount.get("name") == exchange_volume:
                exchange_mounts.append(mount)
    if len(exchange_mounts) != 1:
        errors.append("exchange volume must be mounted exactly once")
    else:
        mount = exchange_mounts[0]
        if mount.get("mountPath") != "/data":
            errors.append("exchange volume must be mounted at /data")
        if mount.get("subPath") != "files" or mount.get("subPathExpr"):
            errors.append("exchange volume must use subPath=files and never subPathExpr")
        if mount.get("readOnly") is True:
            errors.append("exchange volume must be read-write")
    if svc.get("kind") != "Service" or svc.get("spec", {}).get("type") != "ClusterIP":
        errors.append("Service must be ClusterIP")
    if svc.get("metadata", {}).get("name") != "exchange-dav-" + expected_sid:
        errors.append("Service name mismatch")
    if svc.get("spec", {}).get("selector") != plan["service"]["labels"]:
        errors.append("Service selector must target the unique DAV labels")
    if svc.get("spec", {}).get("ports") != [{"name": "https", "protocol": "TCP", "port": 8443, "targetPort": 8443}]:
        errors.append("Service port 8443 mismatch")
    if dav.get("kind") != "NetworkPolicy" or dav.get("metadata", {}).get("namespace") != expected_ns:
        errors.append("DAV NetworkPolicy namespace/kind")
    dspec = dav.get("spec", {})
    if dspec.get("podSelector", {}).get("matchLabels") != plan["service"]["labels"]:
        errors.append("DAV policy must target unique labels")
    if "Ingress" not in dspec.get("policyTypes", []) or "Egress" not in dspec.get("policyTypes", []):
        errors.append("DAV policy must cover ingress and egress")
    if dspec.get("egress") != []:
        errors.append("DAV policy must have no egress allowance")
    ingress = dspec.get("ingress") or []
    if len(ingress) != 1 or len(ingress[0].get("from", [])) != 1:
        errors.append("DAV policy must allow exactly one cloud source")
    else:
        source = ingress[0]["from"][0]
        if source.get("namespaceSelector", {}).get("matchLabels") != {"kubernetes.io/metadata.name": cloud_namespace}:
            errors.append("DAV policy cloud namespace mismatch")
        if source.get("podSelector", {}).get("matchLabels") != cloud_labels:
            errors.append("DAV policy cloud pod labels mismatch")
    if cloud.get("kind") != "NetworkPolicy" or cloud.get("metadata", {}).get("namespace") != cloud_namespace:
        errors.append("cloud NetworkPolicy namespace/kind")
    cspec = cloud.get("spec", {})
    if cspec.get("podSelector", {}).get("matchLabels") != cloud_labels:
        errors.append("cloud policy selector mismatch")
    if cspec.get("policyTypes") != ["Egress"]:
        errors.append("cloud policy must be egress-only")
    egress = cspec.get("egress") or []
    if len(egress) != 2 or len(egress[0].get("to", [])) != 1:
        errors.append("cloud policy must allow exactly the DAV 8443 destination and DNS 53")
    else:
        target = egress[0]["to"][0]
        if target.get("namespaceSelector", {}).get("matchLabels") != {"kubernetes.io/metadata.name": expected_ns}:
            errors.append("cloud policy target namespace mismatch")
        if target.get("podSelector", {}).get("matchLabels") != plan["service"]["labels"]:
            errors.append("cloud policy target labels mismatch")
        if egress[0].get("ports") != [{"protocol": "TCP", "port": 8443}]:
            errors.append("cloud policy target port mismatch")
        dns = egress[1]
        if dns.get("to") != [CLOUD_DNS_PEER]:
            errors.append("cloud policy DNS peer must require kube-system and k8s-app=kube-dns")
        if dns.get("ports") != CLOUD_DNS_PORTS:
            errors.append("cloud policy DNS ports must be exactly UDP/TCP 53")
        if set(dns) - {"to", "ports"}:
            errors.append("cloud policy DNS rule has unexpected fields")
    return errors


def verify_state(state, fixture_path=None, pvc_path=None, pv_path=None, cloud_pod_path=None):
    state = pathlib.Path(state)
    out = {"ok": False, "checks": [], "errors": []}
    def want(cond, message):
        if cond:
            out["checks"].append(message)
        else:
            out["errors"].append(message)
    try:
        plan = json.loads((state / "plan.json").read_text())
        options = load_options(state / "options.json") if (state / "options.json").exists() else None
    except Exception as exc:
        out["errors"].append("state unreadable: %s" % exc)
        return out
    want(plan.get("schema") == SCHEMA, "plan schema")
    want(plan.get("binding", {}).get("storage_id") == plan.get("storage_id"), "storage id consistency")
    want(plan.get("binding", {}).get("enabled") is True, "binding enabled for active plan")
    want(plan.get("namespace") == "coder-u-" + str(plan.get("binding", {}).get("coder_uuid")), "namespace derived from Coder UUID")
    if options is not None:
        want(options.get("tls_verify") is True, "tls_verify strict true")
        want(options.get("enable_sharing") is False, "enable_sharing strict false")
        want(options.get("readonly") is False, "readonly strict false")
    if plan.get("mode") == "disabled":
        want(plan.get("enabled") is False, "disabled plan has enabled false")
        want(not (state / "auth.json").exists(), "disabled plan has no credential file")
        out["ok"] = not out["errors"]
        return out
    if plan.get("mode") == "revoked":
        want(plan.get("enabled") is False, "revoked plan has enabled false")
        try:
            auth = json.loads((state / "auth.json").read_text())
            want(auth.get("enabled") is False, "revoked auth disabled")
        except Exception as exc:
            out["errors"].append("revoked auth unreadable: %s" % exc)
        out["ok"] = not out["errors"]
        return out
    want(plan.get("mode") == "active" and plan.get("enabled") is True, "active plan enabled")
    sid = plan["storage_id"]
    binding = plan.get("binding", {})
    exchange = plan.get("exchange", {})
    want(binding.get("enabled") is True and binding.get("storage_id") == sid, "binding active and consistent")
    want(exchange.get("storage_id") == sid and exchange.get("claim") == "exchange-" + sid, "exchange bound to the claim")
    want(exchange.get("posix_uid") == binding.get("posix_uid"), "exchange UID matches binding")
    want(exchange.get("capacity_bytes") == CAPACITY, "exchange capacity is 10 GiB")
    want(exchange.get("generation") == plan.get("generation") == binding.get("generation"), "exchange generation consistent")
    want(exchange.get("phase") == "ready", "exchange phase ready")
    want(isinstance(exchange.get("pvc_uid"), str) and exchange.get("pvc_uid"), "exchange PVC UID present")
    want(isinstance(exchange.get("volume_handle"), str) and exchange.get("volume_handle"), "exchange volume handle present")
    if fixture_path:
        validate = select_fixture(load_fixtures(fixture_path), sid)
        want(plan.get("binding") == validate["binding"], "plan binding matches fixture")
        want(plan.get("exchange") == validate["exchange"], "plan exchange matches fixture")
    expected_url = "https://exchange-dav-%s.%s.svc:8443/%s/%s/" % (sid, plan["namespace"], plan["binding"]["nc_uid"], sid)
    want(plan.get("service", {}).get("dav_url") == expected_url, "canonical DAV URL and fixed root")
    want(plan.get("service", {}).get("prefix") == "/" + plan["binding"]["nc_uid"] + "/" + sid, "fixed URL prefix")
    want(plan.get("service", {}).get("uid") == plan["binding"]["posix_uid"], "service UID matches binding")
    want(plan.get("service", {}).get("port") == 8443, "service port 8443")
    want(plan.get("service", {}).get("replicas") == 1, "single DAV replica")
    image = plan.get("service", {}).get("image")
    want(isinstance(image, str) and bool(DAV_IMAGE_RE.fullmatch(image)), "service image is an immutable controlled digest")
    want(type(plan.get("image_test_only")) is bool, "test-image marker is a boolean")
    want(plan.get("service", {}).get("image_test_only") is plan.get("image_test_only"), "service test-image marker matches plan")
    want(plan.get("service", {}).get("node_selector") == COMPUTE_NODE_SELECTOR, "service selects compute nodes by nodeSelector")
    mount_plan = plan.get("service", {}).get("mount", {})
    want(mount_plan.get("subPath") == "files", "DAV mount subPath=files")
    want(mount_plan.get("expected_fstype") == "nfs4", "DAV expected fstype nfs4")
    want(mount_plan.get("expected_source") == exchange.get("volume_handle"), "DAV expected source is the bound volume handle")
    nc = plan.get("nextcloud", {})
    want(nc.get("name") == MOUNT_NAME, "Nextcloud mount name")
    if NC_UID_RE.fullmatch(str(nc.get("nc_uid", ""))):
        want(nc.get("nc_uid") == plan["binding"]["nc_uid"], "Nextcloud UID matches binding")
    else:
        out["errors"].append("Nextcloud UID invalid")
    want(nc.get("root") == "/" + sid, "Nextcloud root is exactly storage_id")
    want(nc.get("secure") is True, "Nextcloud secure HTTPS")
    want(nc.get("tls_verify") is True, "Nextcloud TLS verification")
    want(nc.get("enable_sharing") is False, "Nextcloud sharing disabled")
    want(nc.get("readonly") is False, "Nextcloud mount writable")
    want(nc.get("client_credentials") is False, "no client credential in plan")
    want(nc.get("credential_ref", "").startswith("nextcloud-files-external:"), "credential reference only")
    want("password" not in json.dumps(nc), "no plaintext credential in Nextcloud plan")
    expected_host = "https://exchange-dav-%s.%s.svc:8443/%s" % (sid, plan["namespace"], plan["binding"]["nc_uid"])
    if plan.get("test_only_backend"):
        want(nc.get("host", "").startswith("https://127.0.0.1:") and nc.get("host", "").endswith("/" + plan["binding"]["nc_uid"]), "loopback test Nextcloud host")
    else:
        want(nc.get("host") == expected_host, "canonical Nextcloud host")
    try:
        auth = json.loads((state / "auth.json").read_text())
        want(auth.get("enabled") is True, "service auth enabled")
        want(auth.get("generation") == plan["generation"], "auth generation matches plan")
        want(auth.get("password_sha256") == _hash(json.loads((state / "nextcloud-credential.json").read_text())["password"]), "credential hash matches controller credential")
        want(set(auth) == {"enabled", "nc_uid", "storage_id", "generation", "username", "password_sha256"}, "auth file contains only hash fields")
    except Exception as exc:
        out["errors"].append("auth/controller credential invalid: %s" % exc)
    try:
        cred = json.loads((state / "nextcloud-credential.json").read_text())
        want(cred.get("generation") == plan["generation"], "controller credential generation")
        want(cred.get("username") == plan["binding"]["nc_uid"], "controller credential identity")
        mode = os.stat(state / "nextcloud-credential.json").st_mode & 0o777
        want(mode == 0o600, "controller credential file mode 0600")
    except Exception as exc:
        out["errors"].append("controller credential invalid: %s" % exc)
    errors = _validate_manifests(state, plan, (options or {}).get("cloud_namespace", "lab-cloud"), (options or {}).get("cloud_pod_labels", {}))
    for err in errors:
        out["errors"].append("manifest: " + err)
    if pvc_path:
        pvc = json.loads(pathlib.Path(pvc_path).read_text())
        metadata = pvc.get("metadata", {})
        spec = pvc.get("spec", {})
        status = pvc.get("status", {})
        want(metadata.get("name") == plan["exchange"]["claim"], "PVC claim name")
        want(metadata.get("namespace") == plan["namespace"], "PVC namespace")
        want(metadata.get("uid") == plan["exchange"]["pvc_uid"], "PVC UID")
        want(spec.get("storageClassName") == "lab-exchange-longhorn", "PVC class lab-exchange-longhorn")
        want(spec.get("accessModes") == ["ReadWriteMany"], "PVC RWX")
        want(spec.get("resources", {}).get("requests", {}).get("storage") in ("10Gi", "10737418240", 10737418240), "PVC 10 GiB")
        want(status.get("phase") == "Bound", "PVC Bound")
    if pv_path:
        pv = json.loads(pathlib.Path(pv_path).read_text())
        metadata = pv.get("metadata", {})
        spec = pv.get("spec", {})
        want(spec.get("claimRef", {}).get("namespace") == plan["namespace"], "PV claimRef namespace")
        want(spec.get("claimRef", {}).get("name") == plan["exchange"]["claim"], "PV claimRef name")
        want(spec.get("claimRef", {}).get("uid") == plan["exchange"]["pvc_uid"], "PV claimRef PVC UID")
        want(spec.get("csi", {}).get("driver") == "driver.longhorn.io", "PV CSI driver")
        want(spec.get("csi", {}).get("volumeHandle") == plan["exchange"]["volume_handle"], "PV volumeHandle")
        want(spec.get("storageClassName") == "lab-exchange-longhorn", "PV class")
        want(spec.get("persistentVolumeReclaimPolicy") == "Retain", "PV Retain")
        want(spec.get("accessModes") == ["ReadWriteMany"], "PV RWX")
    if cloud_pod_path:
        pod = json.loads(pathlib.Path(cloud_pod_path).read_text())
        labels = pod.get("metadata", {}).get("labels", {})
        want(pod.get("metadata", {}).get("namespace", "lab-cloud") == "lab-cloud", "cloud Pod namespace")
        for key, value in (options or {}).get("cloud_pod_labels", {}).items():
            want(labels.get(key) == value, "cloud Pod label %s=%s" % (key, value))
    out["ok"] = not out["errors"]
    return out


def _snapshot(state):
    plan = json.loads((state / "plan.json").read_text())
    generation = int(plan.get("generation", 1))
    target = state / "snapshots" / ("generation-%d" % generation)
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, mode=0o700)
    for name in ("plan.json", "options.json", "auth.json", "nextcloud-credential.json"):
        source = state / name
        if source.exists():
            shutil.copy2(source, target / name)
    if (state / "manifests").exists():
        shutil.copytree(state / "manifests", target / "manifests")
    return target


def rotate_state(state):
    state = pathlib.Path(state)
    plan = json.loads((state / "plan.json").read_text())
    if plan.get("mode") != "active" or not plan.get("enabled"):
        raise ConfigError("rotate requires an active state")
    options = load_options(state / "options.json")
    generation = int(plan["generation"]) + 1
    fixture = {
        "binding": {**plan["binding"], "generation": generation},
        "exchange": {**plan["exchange"], "generation": generation},
        "namespace": plan["namespace"],
    }
    _snapshot(state)
    names = {"auth_secret": plan["service"]["auth_secret"], "tls_secret": plan["service"]["tls_secret"]}
    _write_active(state, fixture, options, names, generation, _token(),
                  single=bool(plan.get("single_account")))
    return json.loads((state / "plan.json").read_text())


def revoke_state(state):
    state = pathlib.Path(state)
    plan = json.loads((state / "plan.json").read_text())
    if plan.get("mode") != "active" or not plan.get("enabled"):
        raise ConfigError("revoke requires an active state")
    previous = _snapshot(state)
    generation = int(plan["generation"]) + 1
    _write_private(state / "auth.json", json.dumps({
        "enabled": False, "nc_uid": plan["binding"]["nc_uid"],
        "storage_id": plan["storage_id"], "generation": generation,
        "username": plan["binding"]["nc_uid"], "password_sha256": _hash(_token()),
    }, indent=2) + "\n")
    credential = state / "nextcloud-credential.json"
    if credential.exists():
        credential.unlink()
    revoked = {
        "schema": SCHEMA, "enabled": False, "mode": "revoked",
        "storage_id": plan["storage_id"], "namespace": plan["namespace"],
        "binding": plan["binding"], "exchange": plan["exchange"],
        "generation": generation,
        "service": plan["service"], "nextcloud": {**plan["nextcloud"], "mode": "disabled", "credential_ref": ""},
        "single_account": bool(plan.get("single_account")),
        "revocation": {
            "retain_claim": plan["exchange"]["claim"],
            "retain_volume": True,
            "required_actions": [
                "apply disabled auth generation to the DAV service",
                "remove the Nextcloud files_external mount",
                "stop/delete the DAV Deployment and Service after confirming no active upload",
                "retain the exchange PVC and backups",
            ],
            "previous_snapshot": str(previous),
        },
    }
    (state / "plan.json").write_text(json.dumps(revoked, indent=2, ensure_ascii=False) + "\n")
    return revoked


def rollback_state(state, target_generation):
    state = pathlib.Path(state)
    target = state / "snapshots" / ("generation-%d" % int(target_generation))
    if not target.is_dir():
        raise ConfigError("snapshot generation does not exist")
    current = json.loads((state / "plan.json").read_text())
    if current.get("mode") not in ("revoked", "active"):
        raise ConfigError("rollback requires an active or revoked state")
    backup = state / "snapshots" / ("before-rollback-generation-%s" % current.get("generation", "unknown"))
    if backup.exists():
        shutil.rmtree(backup)
    backup.mkdir(parents=True, mode=0o700)
    for name in ("plan.json", "options.json", "auth.json", "nextcloud-credential.json"):
        if (state / name).exists():
            shutil.copy2(state / name, backup / name)
    for name in ("plan.json", "options.json", "auth.json", "nextcloud-credential.json"):
        if (target / name).exists():
            shutil.copy2(target / name, state / name)
    if (target / "manifests").exists():
        if (state / "manifests").exists():
            shutil.rmtree(state / "manifests")
        shutil.copytree(target / "manifests", state / "manifests")
    return json.loads((state / "plan.json").read_text())


def main(argv=None):
    ap = argparse.ArgumentParser(description="W4 R50 exchange plan/credential tool")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("render")
    r.add_argument("--fixtures", required=True)
    r.add_argument("--storage-id", required=True)
    r.add_argument("--options")
    r.add_argument("--out", required=True)
    rs = sub.add_parser("render-single")
    rs.add_argument("--record", required=True)
    rs.add_argument("--expected-binding", required=True)
    rs.add_argument("--options", required=True)
    rs.add_argument("--out", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--state", required=True)
    v.add_argument("--fixtures")
    v.add_argument("--pvc-json")
    v.add_argument("--pv-json")
    v.add_argument("--cloud-pod-json")
    vs = sub.add_parser("verify-single")
    vs.add_argument("--state", required=True)
    vs.add_argument("--record", required=True)
    vs.add_argument("--expected-binding", required=True)
    for name in ("rotate", "revoke"):
        p = sub.add_parser(name)
        p.add_argument("--state", required=True)
    rb = sub.add_parser("rollback")
    rb.add_argument("--state", required=True)
    rb.add_argument("--to-generation", required=True, type=int)
    args = ap.parse_args(argv)
    try:
        if args.command == "render":
            result = render_state(args.fixtures, args.storage_id, args.options, args.out)
        elif args.command == "render-single":
            result = render_single(args.record, args.expected_binding, args.options, args.out)
            artifact = json.loads((pathlib.Path(args.out) / "single-account.json").read_text())
            print(json.dumps({
                "ok": True,
                "mode": result.get("mode"),
                "generation": result.get("generation"),
                "storage_id": result.get("storage_id"),
                "state": artifact["state"],
                "single_account": str((pathlib.Path(args.out) / "single-account.json").resolve()),
                "commands": artifact["commands"],
            }, indent=2, ensure_ascii=False))
            return 0
        elif args.command == "verify":
            result = verify_state(args.state, args.fixtures, args.pvc_json, args.pv_json, args.cloud_pod_json)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["ok"] else 1
        elif args.command == "verify-single":
            result = verify_single(args.state, args.record, args.expected_binding)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0 if result["ok"] else 1
        elif args.command == "rotate":
            result = rotate_state(args.state)
        elif args.command == "revoke":
            result = revoke_state(args.state)
        elif args.command == "rollback":
            result = rollback_state(args.state, args.to_generation)
        else:
            raise ConfigError("unknown command")
        print(json.dumps({"ok": True, "mode": result.get("mode"), "generation": result.get("generation"),
                          "storage_id": result.get("storage_id")}, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
