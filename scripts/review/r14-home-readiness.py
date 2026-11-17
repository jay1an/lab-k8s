#!/usr/bin/env python3
"""Read-only candidate Home prerequisites. Never claims tasks or changes ready.

The coordinator may read the existing runtime token to query the exact private
listener. Only whitelisted non-secret fields are written to the output.
"""
import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import urllib.error
import urllib.request

OWNERS = ("ef9e04e7-5ecd-4248-8d0f-00eaf4a11286", "913005cc-de2e-4ecc-a987-8dd770bcaf98")
ENV = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy")}


def kube(*args):
    result = subprocess.run(["kubectl", *args, "-o", "json"], env=ENV, text=True, capture_output=True, timeout=20)
    return json.loads(result.stdout) if result.returncode == 0 else None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("internal redirect refused")


def main(out):
    rows = {}
    runtime = kube("-n", "lab-runtime-system", "get", "deployment", "lab-runtime")
    rows["runtime"] = {"exists": runtime is not None,
                       "ready_replicas": (runtime or {}).get("status", {}).get("readyReplicas", 0)}
    rows["storage_units"] = {}
    for name in ("lab-storage-executor", "lab-storage-internal-tunnel", "lab-storage-runner"):
        result = subprocess.run(["systemctl", "show", name + ".service", "--property=LoadState,ActiveState"],
                                text=True, capture_output=True, timeout=10)
        rows["storage_units"][name] = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    rows["namespaces"] = {}
    for owner in OWNERS:
        ns = kube("get", "namespace", "coder-u-" + owner)
        rows["namespaces"][owner] = {"exists": ns is not None,
            "owner_matches": (ns or {}).get("metadata", {}).get("labels", {}).get("lab.example/owner-id") == owner}
    service = kube("-n", "lab-policy", "get", "service", "lab-policy-internal")
    ip = (service or {}).get("spec", {}).get("clusterIP")
    rows["policy_desired_state"] = {"reachable": False}
    if ip:
        secret = kube("-n", "lab-policy", "get", "secret", "lab-policy-tokens")
        token64 = (secret or {}).get("data", {}).get("runtime")
        if token64:
            token = base64.b64decode(token64).decode()
            url = "http://" + ip + ":8100/internal/v1/runtime/desired-state"
            request = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
            try:
                with opener.open(request, timeout=10) as response:
                    state = json.load(response)
                rows["policy_desired_state"] = {"reachable": True, "owners": {
                    user["user_id"]: {"namespace_ready": user.get("namespace_ready"),
                        "home_ready": user.get("home", {}).get("ready"),
                        "home_storage_bytes": user.get("quota", {}).get("home_storage_bytes")}
                    for user in state.get("users", []) if user.get("user_id") in OWNERS}}
            except (OSError, ValueError, RuntimeError):
                rows["policy_desired_state"] = {"reachable": False, "error": "private-read-failed"}
            del token
    rows["read_only"] = True
    rows["task_claims"] = 0
    rows["secrets_in_output"] = False
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2))
    print(json.dumps(rows, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    main(parser.parse_args().out)
