"""Idempotent provisioning state machine.

Order of operations is the safety property: identities are reserved durably
first, then the reviewed directory/quota contract runs (which never publishes a
home before its hard limit is set and read back), then the dedicated NFS export
is written and verified, and only then are the PV/PVC objects created. A failure
at any step leaves the binding allocated, never reassigns it and never reports
HomeReady for a directory that is not actually exported.

NamespaceReady and HomeReady are separate facts: the namespace is created by W3
and only verified here; HomeReady is this task's success state.
"""
import time

from . import allocator, config as config_module, kube, model
from .compat import nfs_export, portal_storage, storage
from .kube import Conflict, KubeError
from .registry import now

MANAGED_BY = "lab-storage-v1"


class ProvisioningError(RuntimeError):
    pass


class NotFound(ProvisioningError):
    pass


class Provisioner:
    def __init__(self, config, backend, tree, kube, sleep=time.sleep, exporter=None):
        self.config = config
        self.backend = backend
        self.tree = tree
        self.kube = kube
        self.sleep = sleep
        self.exporter = exporter

    # ---- helpers ---------------------------------------------------------
    def _users(self, document):
        return [
            {"id": key, "uid": user["uid"], "project_id": user["project_id"],
             "quota_mib": user["quota_mib"], "inode_limit": user["inodeLimit"]}
            for key, user in sorted(document["users"].items())
        ]

    def _prepare(self, document):
        storage.prepare(config_module.storage_config(self.config, self._users(document)),
                        self.backend, self.tree)

    def _volumes(self, document, coder_user_id):
        """Render only the reviewed objects this executor is allowed to create."""
        rendered = portal_storage().render(config_module.storage_config(self.config, self._users(document)))
        owner = model.id32(coder_user_id)
        wanted = {"home-" + owner, "lab-home-" + owner}
        if self.config["applyPublicClaims"]:
            wanted |= {"datasets", "models", "lab-datasets-" + owner, "lab-models-" + owner}
        return [item for item in rendered["volumes.json"]["items"] if item["metadata"]["name"] in wanted]

    def _binding(self, user):
        owner = model.id32(user["id"])
        # ADR-002: namespace carries the full canonical UUID, claim carries uuid32.
        return "coder-u-" + user["id"], "home-" + owner, "lab-home-" + owner

    def _apply(self, document, user):
        namespace, claim, volume = self._binding(user)
        if self.kube.namespace_owner(namespace) != user["id"]:
            raise KubeError("namespace is missing or owned by another account; W3 must create it first")
        for manifest in self._volumes(document, user["id"]):
            self.kube.ensure(manifest, namespace if manifest["kind"] == "PersistentVolumeClaim" else None)
        self.kube.wait_claim_bound(namespace, claim, str(user["quota_mib"]) + "Mi",
                                   self.config["timeoutSeconds"], self.sleep, volume=volume)
        return {"namespace": namespace, "claim": claim, "volume": volume, "capacityMib": user["quota_mib"]}

    def _export(self, user):
        """HomeReady requires a verified export that preserves other managed homes."""
        if not self.config["nfsExport"]["enabled"]:
            return {"state": "STATIC", "note": "pilot exports are static and verified separately"}
        if self.exporter is None:
            raise ProvisioningError("dynamic export is enabled but no export manager is configured")
        document = self._registry().load()
        managed = [{"id": key} for key, value in document["users"].items()
                   if value.get("binding") and value.get("state") in ("READY", "ALLOCATED")]
        if not any(item["id"] == user["id"] for item in managed):
            managed.append({"id": user["id"]})
        entries = nfs_export.entries_from_config(self.config, managed)
        result = self.exporter.ensure(entries)
        if result.get("state") != "READY":
            raise ProvisioningError("export readback failed: " + "; ".join(result.get("problems") or ["not ready"]))
        return result

    # ---- public API ------------------------------------------------------
    def provision(self, body):
        request = model.provision_request(body, self.config["minimumQuotaMib"])
        if request["operation"] == "resize":
            return self._resize(request)
        user_id, task_id = request["coder_user_id"], request["task_id"]
        registry = self._registry()
        with registry.lock():
            document = registry.load()
            task = document["tasks"].get(task_id)
            if task is not None:
                if task["coderUserId"] != user_id or task["request"] != {"quota_mib": request["quota_mib"],
                                                                        "username": request["username"]}:
                    raise Conflict("task_id was already used for a different request")
                if task["state"] == "READY":
                    return model.result_document(document["users"][user_id], task)

            user = document["users"].get(user_id)
            if user is None:
                user = {
                    "id": user_id,
                    "uid": allocator.allocate_uid(document["users"]),
                    "project_id": allocator.allocate_project(document["users"], self.backend),
                    "quota_mib": request["quota_mib"],
                    "inodeLimit": self.config["defaultInodeLimit"],
                    "state": "ALLOCATED",
                    "binding": None,
                    "export": None,
                    "createdAt": now(),
                }
                document["users"][user_id] = user
            elif request["quota_mib"] != user["quota_mib"]:
                # A static Retain PV carries the approved capacity. Changing it is a
                # reviewed expansion/migration, not an implicit side effect of a task.
                raise Conflict("changing an existing home quota requires a reviewed expansion step")

            task = {
                "taskId": task_id, "coderUserId": user_id,
                "username": request["username"],
                "request": {"quota_mib": request["quota_mib"], "username": request["username"]},
                "state": "RUNNING", "attempts": (task or {}).get("attempts", 0) + 1,
                "result": None, "error": None, "updatedAt": now(),
            }
            document["tasks"][task_id] = task
            user["lastTask"] = task_id
            registry.save(document)
            registry.journal({"event": "reserved", "task": task_id, "user": user_id,
                              "uid": user["uid"], "project": user["project_id"]})
            try:
                self._prepare(document)
                user["state"] = "PREPARED"
                user["enforce"] = "project-quota"
                registry.save(document)
                binding = self._apply(document, user)
                user["binding"] = {**binding, "verifiedAt": now()}
                user["export"] = self._export(user)
                registry.save(document)
            except Exception as error:  # noqa: BLE001 - every failure must be recorded and sanitized
                task["state"] = "FAILED"
                task["error"] = _safe_error(error)
                task["updatedAt"] = now()
                registry.save(document)
                registry.journal({"event": "failed", "task": task_id, "user": user_id, "error": task["error"]})
                raise ProvisioningError(task["error"]) from None
            user["state"] = "READY"
            task["state"] = "READY"
            task["result"] = binding
            task["error"] = None
            task["updatedAt"] = now()
            registry.save(document)
            registry.journal({"event": "ready", "task": task_id, "user": user_id,
                              "claim": binding["claim"], "namespace": binding["namespace"],
                              "export": (user.get("export") or {}).get("state")})
            return model.result_document(user, task)

    def _resize_binding(self, user, namespace, claim, volume, saved_uid=None):
        """Return existing objects or raise unless every trusted binding field matches."""
        claim_object = self.kube.get("PersistentVolumeClaim", claim, namespace)
        pv = self.kube.get("PersistentVolume", volume)
        if claim_object is None and pv is None:
            return None
        expected_share = self.config["storage"]["storage_root"] + "/users/" + model.id32(user["id"]) + "/home"
        expected_handle = self.config["storage"]["nfs_server"] + "#" + expected_share + "#" + namespace + "-home"
        for object_, kind in ((claim_object, "PersistentVolumeClaim"), (pv, "PersistentVolume")):
            if object_ is None:
                continue
            metadata = object_.get("metadata") or {}
            labels = metadata.get("labels") or {}
            if labels.get("app.kubernetes.io/managed-by") != MANAGED_BY or labels.get("lab.example/owner-id") != user["id"]:
                raise Conflict(kind + " does not belong to this account; refusing maintenance")
        if claim_object is not None:
            if ((claim_object.get("spec") or {}).get("volumeName")) != volume:
                raise Conflict("claim volumeName does not match the account home volume")
        if pv is not None:
            spec = pv.get("spec") or {}
            if spec.get("persistentVolumeReclaimPolicy") != "Retain":
                raise Conflict("home volume is not Retain; refusing maintenance")
            ref = spec.get("claimRef") or {}
            if ref.get("namespace") != namespace or ref.get("name") != claim:
                raise Conflict("volume claimRef does not match the account home")
            claim_uid = ((claim_object or {}).get("metadata") or {}).get("uid")
            pv_uid = ref.get("uid")
            if claim_object is None:
                # The claim was deleted during maintenance; the retained PV must
                # still carry the UID recorded before deletion.
                if pv_uid:
                    if not saved_uid or str(pv_uid) != str(saved_uid):
                        raise Conflict("volume claimRef UID has no trusted prior evidence")
                elif saved_uid:
                    raise Conflict("retained volume lost the verified claimRef UID")
            else:
                if pv_uid and claim_uid and str(pv_uid) != str(claim_uid):
                    raise Conflict("volume claimRef UID does not match the bound claim")
                if pv_uid and not claim_uid:
                    raise Conflict("bound claim is missing its instance UID")
                if claim_uid and not pv_uid:
                    raise Conflict("volume is missing the bound claimRef UID")
                if saved_uid and claim_uid and str(saved_uid) != str(claim_uid):
                    raise Conflict("claim instance UID changed since maintenance started")
            csi = spec.get("csi") or {}
            if csi.get("driver") != "nfs.csi.k8s.io":
                raise Conflict("volume CSI driver is not the reviewed nfs.csi.k8s.io")
            attrs = csi.get("volumeAttributes") or {}
            if attrs.get("server") != self.config["storage"]["nfs_server"]:
                raise Conflict("volume server does not match the configured export")
            if attrs.get("share") != expected_share:
                raise Conflict("volume share does not match the account home")
            if csi.get("volumeHandle") != expected_handle:
                raise Conflict("volume handle does not match the account home")
        return claim_object, pv

    def _resize(self, request):
        user_id, task_id = request["coder_user_id"], request["task_id"]
        target, previous = request["quota_mib"], request["previous_quota_mib"]
        wanted = {"operation": "resize", "previous_quota_mib": previous, "quota_mib": target}
        registry = self._registry()
        with registry.lock():
            document = registry.load()
            user = document["users"].get(user_id)
            if user is None or not user.get("binding") or user.get("state") != "READY":
                raise NotFound("resize requires an existing READY home")
            task = document["tasks"].get(task_id)
            if task is not None:
                if task.get("coderUserId") != user_id or task.get("request") != wanted:
                    raise Conflict("task_id was already used for a different request")
                if task.get("state") == "READY":
                    return model.result_document(user, task)
            if previous != user["quota_mib"] and not (task and user.get("resize", {}).get("taskId") == task_id):
                raise Conflict("previous_quota_bytes does not match the confirmed hard limit")
            if target == previous:
                if task is None:
                    task = {"taskId": task_id, "coderUserId": user_id, "username": request["username"],
                            "request": wanted, "state": "READY",
                            "used_bytes": int(self.backend.quota(user["project_id"]).get("bytesUsed", 0)),
                            "createdAt": now(), "updatedAt": now()}
                    document["tasks"][task_id] = task
                    registry.save(document)
                return model.result_document(user, task)
            namespace, claim, volume = self._binding(user)
            if self.kube.namespace_owner(namespace) != user_id:
                raise KubeError("namespace is missing or owned by another account")
            attached = self.kube.pods_using_claim(namespace, claim)
            if attached:
                raise Conflict("stop workspaces using the home before resizing")
            used = int(self.backend.quota(user["project_id"]).get("bytesUsed", 0))
            target_bytes = target * model.MIB
            if target_bytes < used:
                raise Conflict("target quota is below actual usage")
            if task is None:
                task = {"taskId": task_id, "coderUserId": user_id, "username": request["username"],
                        "request": wanted, "state": "PROVISIONING", "used_bytes": used, "createdAt": now()}
                document["tasks"][task_id] = task
            resume = (user.get("resize") or {})
            stage = resume.get("stage") if resume.get("taskId") == task_id else None
            user["resize"] = {"taskId": task_id, "previous_quota_mib": previous,
                              "quota_mib": target, "stage": stage or "STARTED",
                              "boundUid": resume.get("boundUid")}
            registry.save(document)
            try:
                readback = self.backend.quota(user["project_id"])
                target_user = {"quota_mib": target, "inode_limit": user["inodeLimit"]}
                if stage in ("QUOTA_DONE", "BOUND") and not storage.check_quota(readback, target_user):
                    raise ProvisioningError("resume found a quota that does not match the target")
                current = self._resize_binding(user, namespace, claim, volume, resume.get("boundUid"))
                if current is not None and current[0] is not None:
                    existing_uid = ((current[0].get("metadata") or {}).get("uid"))
                    if existing_uid:
                        user["resize"]["boundUid"] = str(existing_uid)
                if stage in (None, "STARTED"):
                    registry.save(document)
                    self.backend.limit({"project_id": user["project_id"], "quota_mib": target,
                                        "inode_limit": user["inodeLimit"]})
                    readback = self.backend.quota(user["project_id"])
                    if not storage.check_quota(readback, target_user):
                        raise ProvisioningError("hard quota readback does not match the target")
                    user["resize"]["stage"] = "QUOTA_DONE"
                    registry.save(document)
                target_document = model.replace_quota(document, user_id, target)
                if self._resize_binding(user, namespace, claim, volume, user["resize"].get("boundUid")) is not None:
                    self.kube.delete("PersistentVolumeClaim", claim, namespace)
                    self.kube.delete("PersistentVolume", volume)
                for manifest in self._volumes(target_document, user_id):
                    self.kube.ensure(manifest, namespace if manifest["kind"] == "PersistentVolumeClaim" else None)
                self.kube.wait_claim_bound(namespace, claim, str(target) + "Mi",
                                           self.config["timeoutSeconds"], self.sleep, volume=volume)
                bound = self.kube.get("PersistentVolumeClaim", claim, namespace)
                if not bound or kube.quantity_bytes((bound.get("status") or {}).get("capacity", {}).get("storage", "0")) != target_bytes:
                    raise ProvisioningError("recreated claim capacity does not match the target")
                readback = self.backend.quota(user["project_id"])
                if not storage.check_quota(readback, target_user):
                    raise ProvisioningError("hard quota readback does not match the target")
                user["resize"].update({"stage": "BOUND", "used_bytes": int(readback.get("bytesUsed", used))})
                registry.save(document)
                user["quota_mib"] = target
                user["state"] = "READY"
                user.pop("resize", None)
                task.update({"state": "READY", "used_bytes": int(readback.get("bytesUsed", used)),
                             "updatedAt": now()})
                registry.save(document)
                return model.result_document(user, task)
            except (Conflict, KubeError, ProvisioningError) as error:
                task.update({"state": "FAILED", "error": {"code": "RESIZE_FAILED", "message": str(error)[:300]},
                             "updatedAt": now()})
                registry.save(document)
                raise

    def status(self, coder_user_id):
        user_id = model.canonical_uuid(coder_user_id)
        document = self._registry().load()
        if user_id in document["imported"]:
            return legacy_document(document["imported"][user_id])
        user = document["users"].get(user_id)
        if user is None:
            raise NotFound("no storage binding for this account")
        task = document["tasks"].get(user.get("lastTask"))
        if task is None:
            raise ProvisioningError("binding exists without a provisioning task")
        return model.result_document(user, task)

    def record_legacy(self, record):
        """Record an existing binding without moving, chowning or re-homing data."""
        required = {"coder_user_id", "uid", "project_id", "quota_mib", "inode_limit",
                    "namespace", "claim", "volume", "note"}
        if not isinstance(record, dict) or set(record) != required:
            raise ValueError("legacy binding has unknown or missing fields")
        user_id = model.canonical_uuid(record["coder_user_id"])
        for key in ("uid", "project_id", "quota_mib", "inode_limit"):
            if type(record[key]) is not int or record[key] <= 0:
                raise ValueError("legacy binding requires positive integers")
        if record["uid"] == 65534:
            raise ValueError("anonymous UID is reserved")
        quota = self.backend.quota(record["project_id"])
        if quota["blocks"] != record["quota_mib"] * 1024 or quota["softBlocks"] != record["quota_mib"] * 1024:
            raise ValueError("legacy project quota does not match the recorded home limit")
        registry = self._registry()
        with registry.lock():
            document = registry.load()
            if user_id in document["users"] or user_id in document["imported"]:
                raise ValueError("account already has a storage binding")
            if record["uid"] in {u["uid"] for u in document["users"].values()}:
                raise ValueError("POSIX identity already belongs to another account")
            if record["project_id"] in {u["project_id"] for u in document["users"].values()}:
                raise ValueError("project ID already belongs to another account")
            document["imported"][user_id] = {**record, "importedAt": now(), "managed": False}
            registry.save(document)
            registry.journal({"event": "legacy-recorded", "user": user_id,
                              "claim": record["claim"], "namespace": record["namespace"]})
        return legacy_document(document["imported"][user_id])

    def _registry(self):
        from .registry import Registry
        return Registry(self.config["stateDir"], storage.identity(self.config["storage"]),
                        self.config["trustedUid"])


def legacy_document(record):
    return {
        "task_id": None, "coder_user_id": record["coder_user_id"], "state": "READY",
        "namespace_ready": True, "home_ready": True,
        "home": {
            "ready": True, "uid": record["uid"], "gid": record["uid"],
            "project_id": record["project_id"], "quota_mib": record["quota_mib"],
            "inode_limit": record["inode_limit"], "mount_path": None,
            "namespace": record["namespace"], "claim": record["claim"],
            "volume": record["volume"], "reclaim_policy": "Retain",
        },
        "export": {"state": "LEGACY", "note": "pre-existing pilot export, verified separately"},
        "error": None, "attempts": 0, "updated_at": record["importedAt"],
        "legacy": True, "note": record["note"],
    }


def _safe_error(error):
    """Keep operator-useful codes, never echo caller paths or credentials."""
    text = str(error).strip().splitlines()
    message = " ".join(text)[:300] if text else type(error).__name__
    return message
