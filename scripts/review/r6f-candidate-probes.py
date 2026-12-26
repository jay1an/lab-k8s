#!/usr/bin/env python3
"""R6F coordinator review: synthetic DBs, temporary Git fixture, offline render.

No product edits, cluster mutations, real credentials, real restore or root.
The original R6 script remains the historical fault reproducer. This version
supplies a valid positive config, handles a healthy process timeout, and tests
the composed release inputs rather than treating skipped checks as passes.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
from unittest import mock
import uuid

import yaml

ROOT = Path(__file__).resolve().parents[2]
NODE = "/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin/node"
PG = Path("/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin")
LIB = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu"
CODER = "/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder"
ROWS = []


def record(case, ok, evidence):
    row = dict(case=case, passed=bool(ok), evidence=evidence)
    ROWS.append(row)
    print(json.dumps(row, ensure_ascii=False), flush=True)


def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True,
                          timeout=kwargs.pop("timeout", 30), **kwargs)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def psql(sql, db="postgres"):
    return run([PG / "psql", "-h", "127.0.0.1", "-p", "55432", "-U", "labpolicy",
                "-d", db, "-v", "ON_ERROR_STOP=1", "-tAc", sql],
               env=dict(os.environ, LD_LIBRARY_PATH=LIB))


def valid_config():
    cfg = yaml.safe_load((ROOT / "deploy/candidate-config/candidate.example.yaml").read_text())
    cfg.update(environment="candidate", production_ready=True)
    cfg["coder"].update(internal_url="http://coder.lab-coder-official.svc.cluster.local:3000", port=3000)
    admin = str(uuid.uuid4())
    templates = [str(uuid.uuid4()), str(uuid.uuid4())]
    specs = list(cfg["templates"].values())
    cfg["templates"] = dict(zip(templates, specs))
    cfg["bootstrap_admin"]["coder_user_id"] = admin
    cfg["identity_evidence"].update(verified=True, verification_ref="local-probe",
                                     verified_user_ids=[admin], verified_template_ids=templates)
    # Synthetic digests only exercise offline rendering. They are never deployed.
    for name in ("policy", "resources"):
        cfg["images"][name] = {"repository": "registry.lab.internal/lab-" + name,
                               "digest": "sha256:" + hashlib.sha256(name.encode()).hexdigest()}
    return cfg


def config_checks():
    mod = load("r6f_config", ROOT / "deploy/candidate-config/validate_candidate.py")
    cfg = valid_config()
    mod.validate(cfg, for_render=True)
    with tempfile.TemporaryDirectory(prefix="coord-r6f-config-") as name:
        out = Path(name)
        mod.render(cfg, out)
        env = dict(line.split("=", 1) for line in (out / "policy.env").read_text().splitlines())
        record("W2-valid-input-renders-policy-env", env["LAB_POLICY_CODER_PORT"] == "3000",
               {"port": env["LAB_POLICY_CODER_PORT"]})
        patch = yaml.safe_load((out / "deployment.patch.yaml").read_text())
        container = patch["spec"]["template"]["spec"]["containers"][0]
        patch_env = {e["name"]: e.get("value") for e in container["env"]}
        record("W2-runtime-patch-has-same-Coder-port", patch_env.get("LAB_POLICY_CODER_PORT") == "3000",
               {"policy_env_port": env["LAB_POLICY_CODER_PORT"], "patch_port": patch_env.get("LAB_POLICY_CODER_PORT"),
                "unchanged_base_port": "8080"})
        record("W2-runtime-patch-pins-approved-policy-image", "@sha256:" in container.get("image", ""),
               {"patch_image": container.get("image"), "summary_deployable": json.loads((out / "summary.json").read_text())["deployable"]})
        quoted = copy.deepcopy(cfg)
        quoted["pools"]["cpu"]["display_name"] = "实验室 Lab's CPU"
        mod.validate(quoted, for_render=True)
        mod.render(quoted, out)
        db = "coord_r6f_" + uuid.uuid4().hex[:10]
        result = psql("CREATE DATABASE " + db)
        if result.returncode:
            raise RuntimeError(result.stderr)
        try:
            for path in sorted((ROOT / "services/lab-policy/migrations").glob("*.sql")):
                result = psql(path.read_text(), db)
                if result.returncode:
                    raise RuntimeError(result.stderr)
            result = psql((out / "seed.sql").read_text(), db)
            record("W2-seed-accepts-Chinese-and-apostrophe", result.returncode == 0, {"psql_exit": result.returncode})
            if result.returncode:
                raise RuntimeError(result.stderr)
            result = psql("SELECT count(*) FROM platform_admins", db)
            record("W2-seed-bootstraps-independent-admin", result.stdout.strip() == "1", {"count": result.stdout.strip()})
            restore = load("r6f_restore", ROOT / "services/lab-policy/scripts/verify-candidate-db.py")
            # Remove only the synthetic seed's resource-pool insertion; all other
            # data uses the worker fixture with actual current migration columns.
            seed = restore.SEED.replace("INSERT INTO resource_pools (id, display_name) VALUES ('cpu','CPU Pool');", "")
            result = psql(seed, db)
            if result.returncode:
                raise RuntimeError(result.stderr)
            os.environ["PATH"] = str(PG) + os.pathsep + os.environ["PATH"]
            os.environ["LD_LIBRARY_PATH"] = LIB
            dsn = f"postgres://labpolicy@127.0.0.1:55432/{db}?sslmode=disable"
            for label, sql in [
                ("admin", "DELETE FROM platform_admins"),
                ("budget", "UPDATE budgets SET cpu_millicores=cpu_millicores+1"),
                ("binding-template", "UPDATE workspace_bindings SET template_id='88888888-8888-4888-8888-888888888888'"),
                ("reserved-GPU", "UPDATE ledger SET reserved_gpu_standard=reserved_gpu_standard+1"),
                ("pool-lease", "UPDATE resource_pools SET max_lease_seconds=max_lease_seconds+1 WHERE id='cpu'"),
                ("desired-revision", "UPDATE desired_revision SET revision=revision+1"),
                ("Home-registration-time", "UPDATE homes SET registered_at='2026-01-01T00:00:00Z'"),
            ]:
                before = restore.dump(dsn)
                result = psql(sql, db)
                if result.returncode:
                    raise RuntimeError(result.stderr)
                problems = restore.compare(before, restore.dump(dsn))
                record("W2-restore-detects-" + label, bool(problems),
                       {"detected_tables": [p["table"] for p in problems]})
            before = restore.dump(dsn)
            canary = "coordinator-synthetic-audit-canary"
            result = psql("INSERT INTO audit_events(id,action,actor_id,old_state) VALUES ('" + str(uuid.uuid4()) +
                          "','review','11111111-1111-4111-8111-111111111111','{\"token\":\"" + canary + "\"}')", db)
            if result.returncode:
                raise RuntimeError(result.stderr)
            problems = restore.compare(before, restore.dump(dsn))
            record("W2-restore-error-redacts-audit-payload", canary not in json.dumps(problems),
                   {"synthetic_audit_payload_in_output": canary in json.dumps(problems)})
            calls = []
            def fake_run(argv, **kwargs):
                calls.append((argv, kwargs.get("env", {})))
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            with mock.patch.object(restore.subprocess, "run", side_effect=fake_run):
                restore.psql("postgres://probe:synthetic-password@127.0.0.1:55432/probe?sslmode=verify-full&sslrootcert=/tmp/probe-public-ca", "SELECT 1")
            argv, child = calls[0]
            forwarded = repr(argv) + repr(child)
            record("W2-restore-preserves-DSN-auth-and-TLS", "synthetic-password" in forwarded and "verify-full" in forwarded,
                   {"password_forwarded": "synthetic-password" in forwarded, "sslmode_forwarded": "verify-full" in forwarded})
        finally:
            result = psql("DROP DATABASE " + db + " WITH (FORCE)")
            if result.returncode:
                raise RuntimeError(result.stderr)
        explicit = copy.deepcopy(cfg)
        explicit["coder"]["access_url"] += ":443"
        explicit["coder"]["allowed_origins"] = [explicit["coder"]["access_url"]]
        mod.validate(explicit, for_render=True)
        mod.render(explicit, out)
        env = dict(line.split("=", 1) for line in (out / "policy.env").read_text().splitlines())
        record("W2-render-normalizes-browser-default-port", env["LAB_POLICY_ALLOWED_ORIGINS"] == "https://coder-candidate.lab.internal",
               {"rendered_allowed_origins": env["LAB_POLICY_ALLOWED_ORIGINS"]})
        blocked = copy.deepcopy(cfg)
        blocked["images"]["policy"]["digest"] = ""
        mod.render(blocked, out)
        record("W2-blocked-render-leaves-no-stale-patch", not (out / "deployment.patch.yaml").exists(),
               {"summary_deployable": json.loads((out / "summary.json").read_text())["deployable"],
                "old_patch_still_exists": (out / "deployment.patch.yaml").exists()})


def pack_and_coder_checks(pack):
    if pack and pack.is_dir():
        result = run(["python3", ROOT / "deploy/platform/runtime/build-pack.py", "--verify", pack])
        record("W1-provided-pack-verifies", result.returncode == 0, {"exit": result.returncode})
        found = [p.name for p in (pack / "providers").rglob("terraform-provider-*")]
        record("W1-provided-pack-has-all-three-providers", all(any("terraform-provider-" + k in p for p in found) for k in ["coder", "kubernetes", "external"]),
               {"provider_files": found})
        with tempfile.TemporaryDirectory(prefix="coord-r6f-pack-") as name:
            temp = Path(name) / "pack"
            def clone(src, dst):
                if "/bin/" in str(src):
                    os.link(src, dst)
                    return dst
                return shutil.copy2(src, dst)
            shutil.copytree(pack, temp, copy_function=clone)
            (temp / "terraformrc").write_text("provider_installation { direct {} }\n")
            result = run(["python3", ROOT / "deploy/platform/runtime/build-pack.py", "--verify", temp])
            record("W1-verify-rejects-config-tampering", result.returncode != 0, {"exit": result.returncode})
    w1 = list(yaml.safe_load_all((ROOT / "deploy/candidate-artifacts/runtime-pvc.yaml").read_text()))
    claim = next(o for o in w1 if o["kind"] == "PersistentVolumeClaim")
    base = ROOT / "deploy/coder-candidate"
    with tempfile.TemporaryDirectory(prefix="coord-r6f-render-") as name:
        inputs = Path(name) / "inputs.env"
        rendered = Path(name) / "rendered.yaml"
        text = (base / "inputs.example.env").read_text()
        inputs.write_text(text)
        result = run(["sh", base / "render.sh", "--inputs", inputs, "--out", rendered])
        record("W3-candidate-offline-render", result.returncode == 0, {"exit": result.returncode})
        objects = list(yaml.safe_load_all(rendered.read_text()))
        config = next(o for o in objects if o["kind"] == "ConfigMap")["data"]
        pod = next(o for o in objects if o["kind"] == "Deployment")["spec"]["template"]["spec"]
        pvc = next(v for v in pod["volumes"] if v["name"] == "runtime")["persistentVolumeClaim"]["claimName"]
        record("W1-W3-runtime-PVC-names-agree", pvc == claim["metadata"]["name"],
               {"W1_claim": claim["metadata"]["name"], "W3_mount_claim": pvc})
        tolerations = pod.get("tolerations", [])
        tolerates = any(t.get("key") in (None, "node-role.kubernetes.io/control-plane") and
                        t.get("operator", "Equal") == "Exists" and t.get("effect", "NoSchedule") == "NoSchedule" for t in tolerations)
        record("W3-Coder-tolerates-runtime-volume-node", tolerates,
               {"volume_node": "lab-control-01", "observed_taint": "node-role.kubernetes.io/control-plane:NoSchedule", "tolerations": tolerations})
        child = {k: v for k, v in os.environ.items() if not k.startswith("CODER_")}
        child.update(CODER_WILDCARD_ACCESS_URL=config["CODER_WILDCARD_ACCESS_URL"])
        try:
            result = run([CODER, "server", "--http-address", "127.0.0.1:0", "--access-url", "http://127.0.0.1:39999",
                          "--provisioner-daemons", "0", "--postgres-url", "postgres://probe@127.0.0.1:1/probe?sslmode=disable"],
                         env=child, timeout=4)
            output = result.stdout + result.stderr
            parsed = "Started HTTP listener" in output
        except subprocess.TimeoutExpired as exc:
            output = (exc.stdout or b"") + (exc.stderr or b"")
            if isinstance(output, bytes):
                output = output.decode(errors="replace")
            parsed = "Started HTTP listener" in output
        record("W3-official-Coder-accepts-wildcard", parsed and "hostname pattern must not contain a scheme" not in output,
               {"listener_started": parsed, "hostname": config["CODER_WILDCARD_ACCESS_URL"]})
        for label, mutated in [
            ("invalid-IPv4", text.replace("10.0.0.179/32", "999.0.0.179/32")),
            ("invalid-Policy-port", text.replace("svc.cluster.local:8100", "svc.cluster.local:81000")),
        ]:
            inputs.write_text(mutated)
            result = run(["sh", base / "render.sh", "--check-inputs", "--inputs", inputs])
            record("W3-rejects-" + label, result.returncode != 0, {"exit": result.returncode})


def portal_metadata_checks():
    with tempfile.TemporaryDirectory(prefix="coord-r6f-git-") as name:
        temp = Path(name)
        files = ["web/lab-portal/shared-inputs.json", "web/lab-portal/scripts/build-inputs.mjs",
                 "contracts/portal-apis.json", "web/lab-portal/package.json", "web/lab-portal/package-lock.json", "web/lab-portal/vite.config.ts",
                 "web/lab-portal/src/App.tsx", "web/lab-portal/scripts/write-build-metadata.mjs",
                 "web/lab-portal/scripts/check-production-bundle.mjs", "deploy/lab-portal-candidate/Dockerfile",
                 "deploy/lab-portal-candidate/nginx.conf", "deploy/lab-portal-candidate/scripts/package-release.mjs",
                 "deploy/lab-portal-candidate/scripts/validate-candidate.mjs"]
        files += [str(p.relative_to(ROOT)) for p in (ROOT / "deploy/lab-portal-candidate/k8s").glob("*.yaml")]
        for relative in files:
            target = temp / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, target)
        (temp / ".gitignore").write_text("web/lab-portal/dist/\ntarget/\n")
        run(["git", "init", "-q"], cwd=temp)
        run(["git", "add", "."], cwd=temp)
        result = run(["git", "-c", "user.name=Coordinator Test", "-c", "user.email=review@invalid", "commit", "-qm", "synthetic fixture"], cwd=temp)
        if result.returncode:
            raise RuntimeError(result.stderr)
        portal = temp / "web/lab-portal"
        shutil.copytree(ROOT / "web/lab-portal/dist", portal / "dist")
        app = portal / "src/App.tsx"
        app.write_text(app.read_text() + "\n// coordinator dirty-source probe\n")
        child = dict(os.environ, VITE_CODER_ACCESS_URL="https://coder-candidate.lab.internal",
                     VITE_CODER_APP_HOSTNAME="*.apps.coder-candidate.lab.internal", VITE_PORTAL_ENV="production", VITE_ALLOW_FIXTURE="false")
        child.pop("PORTAL_SOURCE_REF", None)
        result = run([NODE, portal / "scripts/write-build-metadata.mjs"], cwd=portal, env=child)
        if result.returncode:
            raise RuntimeError(result.stderr)
        meta = json.loads((portal / "dist/build-metadata.json").read_text())
        dirty = run(["git", "status", "--porcelain", "--", "web/lab-portal"], cwd=temp).stdout.strip()
        record("W4-metadata-detects-dirty-product-source", meta["dirty"] is True,
               {"git_confirms_dirty": bool(dirty), "metadata_dirty": meta["dirty"]})
        run(["git", "checkout", "--", "web/lab-portal/src/App.tsx"], cwd=temp)
        result = run([NODE, temp / "deploy/lab-portal-candidate/scripts/package-release.mjs"], cwd=temp, env=child)
        record("W4-package-rejects-build-from-dirty-source", result.returncode != 0,
               {"package_exit_after_source_reset": result.returncode})
        deploy = temp / "deploy/lab-portal-candidate/k8s/deployment.yaml"
        deploy.write_text(deploy.read_text().replace("REPLACE_WITH_IMMUTABLE_IMAGE", "registry.lab.internal/portal@sha256:" + hashlib.sha256(b"fixture").hexdigest()))
        policy = temp / "deploy/lab-portal-candidate/k8s/networkpolicy.yaml"
        policy.write_text(policy.read_text().replace("REPLACE_WITH_GATEWAY_NAMESPACE_LABEL", "fixture"))
        commands = temp / "commands"
        commands.mkdir()
        fake = commands / "kubectl"
        fake.write_text("#!/bin/sh\necho 'synthetic renderer failure' >&2\nexit 2\n")
        fake.chmod(0o755)
        child["PATH"] = str(commands) + os.pathsep + child["PATH"]
        result = run([NODE, temp / "deploy/lab-portal-candidate/scripts/validate-candidate.mjs"], cwd=temp, env=child)
        record("W4-deployment-check-rejects-failed-render", result.returncode != 0,
               {"exit_with_failed_kustomize": result.returncode})


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--section", choices=["all", "config", "pack-coder", "portal"], default="all")
    parser.add_argument("--pack", type=Path, default=Path("/tmp/r6f-pack"))
    args = parser.parse_args()
    ROOT = args.repo.resolve()
    for section, fn in [("config", config_checks), ("pack-coder", lambda: pack_and_coder_checks(args.pack)), ("portal", portal_metadata_checks)]:
        if args.section in ("all", section):
            fn()
    out = ROOT / "target/review-round6-fixes"
    out.mkdir(parents=True, exist_ok=True)
    (out / ("probes-" + args.section + ".json")).write_text(json.dumps(ROWS, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"passed": sum(r["passed"] for r in ROWS), "failed": sum(not r["passed"] for r in ROWS)}))
    return int(any(not r["passed"] for r in ROWS))


if __name__ == "__main__":
    raise SystemExit(main())
