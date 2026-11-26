#!/usr/bin/env python3
"""Check cross-owner mount rejection and network isolation without creating Pods."""
import json
import subprocess

from common import BUNDLE, kubeops, internal_storage, Client, secret, save, private_write
from cpu_trial import STATE, exec_python


def main():
    state = json.loads(STATE.read_text())
    if not state.get("shared_io"):
        raise ValueError("actual positive IO controls are required")
    a = state["workspaces"]["r22-home-a1"]
    b = state["workspaces"]["r22-home-b1"]
    deployment = kubeops.get("deployment", "coder-" + b["id"], b["namespace"])
    volumes = deployment["spec"]["template"]["spec"]["volumes"]
    indexes = [i for i, v in enumerate(volumes) if "persistentVolumeClaim" in v]
    if len(indexes) != 1:
        raise ValueError("expected exactly one owner Home mount")
    patch = [{"op": "test", "path": "/metadata/resourceVersion", "value": deployment["metadata"]["resourceVersion"]},
             {"op": "replace", "path": "/spec/template/spec/volumes/" + str(indexes[0]) + "/persistentVolumeClaim/claimName",
              "value": a["home_claim"]}]
    runtime = Client(internal_storage().origin, {
        "Authorization": "Bearer " + secret("lab-runtime-system", "lab-runtime-policy-token", "token")})
    desired, _ = runtime.call("GET", "/internal/v1/runtime/desired-state")
    provisioner = desired["provisioner"]
    sa = "system:serviceaccount:" + provisioner["namespace"] + ":" + provisioner["service_account"]
    result = subprocess.run(["kubectl", "--request-timeout=12s", "--as=" + sa,
        "-n", b["namespace"], "patch", "deployment", deployment["metadata"]["name"],
        "--type=json", "-p", json.dumps(patch), "--dry-run=server"], env=kubeops.ENV,
        capture_output=True, text=True, timeout=25)
    save("cross-owner-mount-rejected", {"exit_code": result.returncode, "stderr": result.stderr,
        "server_dry_run": True, "created": False})
    if (result.returncode == 0 or "admission webhook" not in result.stderr
            or not any(s in result.stderr.lower() for s in ("claim", "volume", "home"))):
        raise ValueError("cross-owner mount did not fail at the intended admission boundary")
    pvc = kubeops.get("pvc", a["home_claim"], a["namespace"])
    service = kubeops.get("service", pvc["spec"]["volumeName"], "longhorn-system")
    ip = service["spec"]["clusterIP"]
    code = ("import socket,json; targets=" + repr([(ip, 2049), ("192.168.1.201", 2049)]) +
            "; results=[]\nfor host,port in targets:\n try:\n  s=socket.create_connection((host,port),2); s.close(); results.append({'host':host,'port':port,'connected':True})\n except OSError as e:\n  results.append({'host':host,'port':port,'connected':False,'error':type(e).__name__})\nprint(json.dumps(results))")
    connections = json.loads(exec_python(b, code))
    if any(r["connected"] or r.get("error") != "TimeoutError" for r in connections):
        save("cross-owner-network-result", connections)
        raise ValueError("cross-owner NFS isolation did not produce the expected deny timeout")
    kubernetes = kubeops.get("service", "kubernetes", "default")
    exec_python(b, "import socket; assert socket.gethostbyname('kubernetes.default.svc.cluster.local') == " + repr(kubernetes["spec"]["clusterIP"]))
    save("cross-owner-network-result", {"from_owner": b["owner"], "targets": connections,
        "b_own_home_positive_io": True, "b_cluster_dns_positive": True,
        "b_agent_connected": b.get("agent_connected", False)})
    state["cross_owner_mount_rejected"] = True
    state["cross_owner_nfs_blocked"] = True
    private_write(STATE, state)
    print("cross-owner forged mount rejected; A share-manager and NAS RPC blocked from B", flush=True)


if __name__ == "__main__":
    main()
