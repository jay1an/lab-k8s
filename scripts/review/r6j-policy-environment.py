#!/usr/bin/env python3
"""Compose the actual candidate patch offline, test explicit env on real Policy.

Only synthetic secrets/random loopback PostgreSQL are used. No cluster calls
apart from offline kubectl kustomize; no apply/dry-run or real Secret reads.
"""
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import urllib.request
import uuid

import yaml

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "target/review-round6-joint"
PG = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin"
LIB = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    common = load("r6j_common", ROOT / "scripts/review/r6f-candidate-probes.py")
    config = load("r6j_config", ROOT / "deploy/candidate-config/validate_candidate.py")
    cfg = common.valid_config()
    config.validate(cfg, for_render=True)
    with tempfile.TemporaryDirectory(prefix="coord-r6j-policy-") as name:
        temp = Path(name)
        config.render(cfg, temp)
        patch = yaml.safe_load((temp / "deployment.patch.yaml").read_text())
        patch.update(apiVersion="apps/v1", kind="Deployment", metadata={"name": "lab-policy", "namespace": "lab-policy"})
        (temp / "patch.yaml").write_text(yaml.safe_dump(patch))
        (temp / "base.yaml").write_text((ROOT / "services/lab-policy/deploy/lab-policy.yaml").read_text())
        (temp / "kustomization.yaml").write_text("resources: [base.yaml]\npatchesStrategicMerge: [patch.yaml]\n")
        result = subprocess.run(["kubectl", "kustomize", str(temp)], capture_output=True, text=True, check=True)
        docs = list(yaml.safe_load_all(result.stdout))
        dep = next(d for d in docs if d["kind"] == "Deployment")
        container = dep["spec"]["template"]["spec"]["containers"][0]
        declared = {e["valueFrom"]["secretKeyRef"]["name"] for e in container["env"] if "valueFrom" in e}
        undeclared = [e["secretRef"]["name"] for e in container.get("envFrom", [])
                      if "secretRef" in e and not e["secretRef"].get("optional", False) and e["secretRef"]["name"] not in declared]
        rows = [{"case": "W2-no-undeclared-required-legacy-Secret", "passed": not undeclared,
                 "evidence": {"undeclared_envFrom": undeclared}}]
        db = "coord_env_" + uuid.uuid4().hex[:10]
        created = common.psql("CREATE DATABASE " + db)
        if created.returncode:
            raise RuntimeError(created.stderr)
        child = dict(os.environ)
        for key in list(child):
            if key.startswith("LAB_POLICY_"):
                child.pop(key)
        public, internal = port(), port()
        # Resolve synthetic native refs. The old undeclared envFrom is deliberately
        # NOT fabricated; the separate failing check above records that gap.
        for entry in container["env"]:
            key = entry["name"]
            child[key] = entry.get("value", "synthetic-" + key.lower() + "-000000000000000000000000")
        child.update(LAB_POLICY_DATABASE_URL=f"postgres://labpolicy@127.0.0.1:55432/{db}?sslmode=disable",
                     LAB_POLICY_PUBLIC_LISTEN=f"127.0.0.1:{public}", LAB_POLICY_INTERNAL_LISTEN=f"127.0.0.1:{internal}",
                     LAB_POLICY_CODER_URL="http://127.0.0.1:1", LAB_POLICY_RESOURCES_URL="http://127.0.0.1:1")
        binary = OUT / "policy-env-probe"
        subprocess.run(["/home/jay1an/coder/tools/go/bin/go", "build", "-o", str(binary), "./cmd/lab-policy"],
                       cwd=ROOT / "services/lab-policy", check=True, capture_output=True)
        proc = None
        try:
            with open(OUT / "policy-env.log", "w") as log:
                proc = subprocess.Popen([str(binary)], env=child, stdout=log, stderr=subprocess.STDOUT)
                for _ in range(100):
                    try:
                        with OPENER.open(f"http://127.0.0.1:{public}/healthz", timeout=1) as response:
                            if response.status == 200:
                                break
                    except OSError:
                        pass
                    time.sleep(0.1)
                req = urllib.request.Request(f"http://127.0.0.1:{internal}/internal/v1/runtime/desired-state",
                                             headers={"Authorization": "Bearer " + child["LAB_POLICY_RUNTIME_TOKEN"]})
                with OPENER.open(req, timeout=3) as response:
                    data = json.load(response)
                rows.append({"case": "W2-composed-explicit-env-projects-3000", "passed": data["coder"]["service_port"] == 3000,
                             "evidence": {"coder": data["coder"], "provisioner": data["provisioner"]}})
        finally:
            if proc is not None:
                proc.terminate()
                proc.wait(timeout=10)
            common.psql("DROP DATABASE " + db + " WITH (FORCE)")
    (OUT / "policy-environment.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(json.dumps(rows, indent=2))
    return int(any(not row["passed"] for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
