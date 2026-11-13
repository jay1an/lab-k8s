"""Render first-time tenant preparation from trusted portal accounts and storage bindings."""
import re
import uuid

from storage import integer

OWNER = "lab.example/owner-id"
RUNTIME_LABEL = "lab.example/managed-by"
CONTROLLER_ROLE = "lab-workspace-controller"
OBSERVER_ROLE = "lab-portal-observer-personal"


def dns_label(value):
    return isinstance(value, str) and len(value) <= 63 and re.fullmatch(
        r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", value
    )


def validate_names(config, portal_namespace, datasets, models):
    owners = [uuid.UUID(user["id"]).hex for user in config["users"]]
    if not all(dns_label(value) for value in (portal_namespace, datasets, models)):
        raise ValueError("workspace plan requires valid DNS labels")
    if portal_namespace in {"coder-u-" + user["id"] for user in config["users"]}:
        raise ValueError("portal service accounts must be outside the user namespace")
    claims = {"home-" + owner for owner in owners}
    if datasets == models or datasets in claims or models in claims:
        raise ValueError("public claims must be distinct from each other and home claims")


def account_settings(accounts, users):
    if not isinstance(accounts, list) or not 1 <= len(accounts) <= 10000:
        raise ValueError("expected a bounded array of portal accounts")
    indexed = {}
    for record in accounts:
        if not isinstance(record, dict) or not isinstance(record.get("user"), dict):
            raise ValueError("invalid portal account record")
        identifier = record["user"].get("id")
        if not isinstance(identifier, str) or identifier in indexed:
            raise ValueError("missing or duplicate portal account UUID")
        indexed[identifier] = record

    for binding in users:
        record = indexed.get(binding["id"])
        if record is None:
            raise ValueError("storage binding has no matching portal account")
        user = record["user"]
        uid = integer(user.get("uid"), 10000, 2147483647)
        gid = integer(user.get("gid"), 10000, 2147483647)
        settings = record.get("settings")
        if record.get("role") != "user" or not isinstance(settings, dict) or settings.get("disabled") is not False:
            raise ValueError("workspace plan requires an enabled ordinary account")
        if uid != binding["uid"] or gid != uid:
            raise ValueError("portal POSIX identity differs from storage binding")
        home = integer(settings.get("homeGib"), 1, 1024)
        if home * 1024 != binding["quota_mib"]:
            raise ValueError("portal home limit differs from storage hard quota plan")
        yield binding, {
            "pods": str(integer(settings.get("activeWorkspaces"), 1, 4294967295)),
            "cpu": str(integer(settings.get("cpuMillis"), 1, 4294967295)) + "m",
            "memory": str(integer(settings.get("memoryMib"), 1, 4294967295)) + "Mi",
        }


def workspace_objects(config, accounts, portal_namespace):
    namespaces, tenant = [], []
    for binding, quota in account_settings(accounts, config["users"]):
        owner = uuid.UUID(binding["id"]).hex
        namespace = "coder-u-" + str(uuid.UUID(binding["id"]))
        labels = {OWNER: binding["id"], RUNTIME_LABEL: "lab-runtime"}
        namespaces.append({
            "apiVersion": "v1", "kind": "Namespace",
            "metadata": {
                "name": namespace,
                "labels": {**labels, **{
                    f"pod-security.kubernetes.io/{mode}": "restricted"
                    for mode in ("enforce", "audit", "warn")
                }},
                "annotations": {
                    "resources.lab.internal/storage-verified": "false",
                    "resources.lab.internal/network-verified": "false",
                },
            },
        })

        def metadata(name):
            return {"name": name, "namespace": namespace, "labels": labels}

        tenant.append({
            "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
            "metadata": metadata("default-deny"),
            "spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
        })
        tenant.append({
            "apiVersion": "v1", "kind": "ResourceQuota",
            "metadata": metadata("workspace-quota"),
            "spec": {"hard": {"pods": quota["pods"], **{
                f"{kind}.{resource}": quota[resource]
                for kind in ("requests", "limits") for resource in ("cpu", "memory")
            }}},
        })
        for role, service_account in (
            (CONTROLLER_ROLE, "lab-operator"), (OBSERVER_ROLE, "lab-portal-observer"),
        ):
            tenant.append({
                "apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding",
                "metadata": metadata(role),
                "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": role},
                "subjects": [{"kind": "ServiceAccount", "name": service_account, "namespace": portal_namespace}],
            })
    return (
        {"apiVersion": "v1", "kind": "List", "items": namespaces},
        {"apiVersion": "v1", "kind": "List", "items": tenant},
    )
