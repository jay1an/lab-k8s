"""Non-root one-time initialization of the single per-person `files` subdirectory."""
from __future__ import annotations
import json, os, stat, pathlib
try:
    from . import contract, verify
except ImportError:
    import contract, verify

BOOTSTRAP_SCRIPT = r'''
import json, os, stat, sys
root="/bootstrap"; uid=int(sys.argv[1]); gid=int(sys.argv[2]); sid=sys.argv[3]; claim=sys.argv[4]; coder=sys.argv[5]; pvc_uid=sys.argv[6]; handle=sys.argv[7]; generation=int(sys.argv[8])
def fail(m):
    print(json.dumps({"verified": False, "error": m})); sys.exit(1)
def check_root():
    st=os.lstat(root)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode): fail("root is not a real directory")
    entries=set(os.listdir(root)) - {"lost+found", "files"}
    if entries: fail("unexpected entries in volume root")
    lf=os.lstat(root+"/lost+found")
    if stat.S_ISLNK(lf.st_mode) or not stat.S_ISDIR(lf.st_mode): fail("lost+found is not a safe directory")
    p=root+"/files"
    if not os.path.lexists(p):
        os.mkdir(p, 0o700)
        os.chmod(p, 0o700)
    st=os.lstat(p)
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode): fail("files is not a real directory")
    if st.st_uid != uid or st.st_gid != gid: fail("files owner/gid mismatch")
    if stat.S_IMODE(st.st_mode) != 0o700: fail("files mode must be 0700")
    return st
st=check_root()
lf=os.lstat(root+"/lost+found")
print(json.dumps({"verified": True, "source": "isolated-init-observation", "storage_id": sid,
                  "coder_uuid": coder, "pvc_uid": pvc_uid, "volume_handle": handle, "generation": generation,
                  "files": {"path": "files", "uid": st.st_uid, "gid": st.st_gid,
                  "mode": "0700", "exists": True}, "lost_found": {"path": "lost+found", "uid": lf.st_uid,
                  "gid": lf.st_gid, "mode": format(stat.S_IMODE(lf.st_mode), "04o"), "is_dir": True,
                  "is_symlink": False}, "no_symlinks": True}))
'''

def initialize(root, uid, gid, storage_id="", coder_uuid="", pvc_uid="", volume_handle="", generation=None, enforce_process=False):
    """Offline-testable core of the bootstrap command; never chmods recursively."""
    require = contract.require
    require(type(uid) is int and uid >= 1000 and uid != 99 and type(gid) is int and gid >= 0, "ordinary uid/gid required")
    if enforce_process:
        require(os.getuid() == uid and os.getgid() == gid, "bootstrap process uid/gid must equal trusted binding")
    root = pathlib.Path(root)
    st = os.lstat(root)
    require(not stat.S_ISLNK(st.st_mode) and stat.S_ISDIR(st.st_mode), "volume root must be a real directory")
    entries = set(os.listdir(root)) - {"lost+found", "files"}
    require(not entries, "unexpected entries in volume root")
    # The real volume's lost+found mode is reported from stat; it is never assumed or changed.
    lf = os.lstat(root / "lost+found")
    require(not stat.S_ISLNK(lf.st_mode) and stat.S_ISDIR(lf.st_mode), "lost+found must be a safe directory")
    files = root / "files"
    if not os.path.lexists(files):
        os.mkdir(files, 0o700)
        os.chmod(files, 0o700)
    fst = os.lstat(files)
    require(not stat.S_ISLNK(fst.st_mode) and stat.S_ISDIR(fst.st_mode), "files must be a real directory")
    require(fst.st_uid == uid and fst.st_gid == gid, "files owner/gid mismatch")
    require(stat.S_IMODE(fst.st_mode) == 0o700, "files mode must be 0700")
    return {"verified": True, "source": "isolated-init-observation", "storage_id": storage_id,
            "coder_uuid": coder_uuid, "pvc_uid": pvc_uid, "volume_handle": volume_handle,
            "generation": generation,
            "files": {"path": "files", "uid": fst.st_uid, "gid": fst.st_gid, "mode": "0700", "exists": True},
            "lost_found": {"path": "lost+found", "uid": lf.st_uid, "gid": lf.st_gid,
                           "mode": format(stat.S_IMODE(lf.st_mode), "04o"),
                           "is_dir": True, "is_symlink": False},
            "no_symlinks": True}

def pod_plan(row, candidate, observation, image="lab-exchange/bootstrap:local"):
    """Only a pending-stage, enabled, preflight-verified binding gets a Pod plan."""
    b = contract.validate_pending_row(row)
    require = contract.require
    require(candidate.get("enabled") is True, "candidate is disabled; bootstrap not enabled")
    obj = next((o for o in candidate.get("objects", []) if o.get("binding", {}).get("storage_id") == b["storage_id"]), None)
    require(obj is not None, "candidate binding missing")
    # A row and candidate are two views of the same trusted binding: compare all six fields,
    # namespace, pending exchange, PVC namespace/claim and generation. Never mix identities.
    require(obj.get("binding") == b and obj.get("namespace") == row.get("namespace"), "row/candidate binding or namespace differs")
    require(row.get("pending") == obj.get("pending"), "row/candidate pending differs")
    require(b.get("enabled") is True and contract.validate_binding(b).get("generation") == b.get("generation"),
            "disabled/invalid binding")
    require(obj.get("claim") == "exchange-" + b["storage_id"] and obj["pvc"]["metadata"]["namespace"] == "coder-u-" + b["coder_uuid"],
            "candidate claim/namespace mismatch")
    pre = verify.ready_from_observation(candidate, observation, b["storage_id"])
    require(pre is not None, "trusted observation does not identify the pending PVC")
    # Preflight uses the internal validator, but its outward result is never a ready recommendation.
    result = verify.verify(candidate, pre, observation, require_bootstrap=False)
    require(result.get("publishable") is True, "bootstrap preflight observation failed")
    ns, claim = obj["namespace"], obj["claim"]
    pod = {"apiVersion": "v1", "kind": "Pod",
           "metadata": {"name": "exchange-bootstrap-" + b["storage_id"], "namespace": ns,
                        "labels": {"app": "lab-exchange-bootstrap", "lab.example/storage-id": b["storage_id"],
                                   "lab.example/generation": str(b["generation"])}},
           "spec": {"automountServiceAccountToken": False, "restartPolicy": "Never",
                    "securityContext": {"runAsNonRoot": True, "runAsUser": b["posix_uid"], "runAsGroup": b["posix_uid"],
                                        "fsGroup": b["posix_uid"], "seccompProfile": {"type": "RuntimeDefault"}},
                    "containers": [{"name": "bootstrap", "image": image, "imagePullPolicy": "Never",
                                    "command": ["python3", "-IB", "-c", BOOTSTRAP_SCRIPT, str(b["posix_uid"]),
                                                str(b["posix_uid"]), b["storage_id"], claim, b["coder_uuid"],
                                                observation.get("pvc_uid", ""), observation.get("volume_handle", ""),
                                                str(b["generation"])],
                                    "securityContext": {"runAsNonRoot": True, "runAsUser": b["posix_uid"],
                                                        "runAsGroup": b["posix_uid"], "allowPrivilegeEscalation": False,
                                                        "readOnlyRootFilesystem": True,
                                                        "capabilities": {"drop": ["ALL"]}},
                                    "resources": {"requests": {"cpu": "50m", "memory": "64Mi"},
                                                  "limits": {"cpu": "250m", "memory": "256Mi"}},
                                    "volumeMounts": [{"name": "bootstrap", "mountPath": "/bootstrap"}]}],
                    "volumes": [{"name": "bootstrap", "persistentVolumeClaim": {"claimName": claim}}]}}
    return {"schema": 1, "enabled": True, "pod": pod, "bootstrap_required": True,
            "command": pod["spec"]["containers"][0]["command"],
            "expected": {"preflight_ok": True, "problems": [], "bootstrap_required": True,
                         "note": "initialization preflight only; run formal verify with real bootstrap observation before ready"}}
