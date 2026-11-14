#!/usr/bin/env python3
"""Coordinator acceptance probes. Local files, synthetic PostgreSQL and loopback only.

No cluster API calls, host sockets, deployment, real backups or product edits.
The optional nginx executable is an extracted user-space package, never installed.
"""
import argparse
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid

import yaml

ROOT = Path(__file__).resolve().parents[2]
NODE = "/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin/node"
PG = Path("/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin")
LIB = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu"
CODER = "/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
RESULTS = []


def record(case, passed, evidence):
    row = dict(case=case, passed=bool(passed), evidence=evidence)
    RESULTS.append(row)
    print(json.dumps(row, ensure_ascii=False), flush=True)


def run(argv, **kwargs):
    return subprocess.run([str(x) for x in argv], capture_output=True, text=True,
                          timeout=kwargs.pop("timeout", 30), **kwargs)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def psql(sql, db="postgres"):
    return run([PG / "psql", "-h", "127.0.0.1", "-p", "55432", "-U", "labpolicy",
                "-d", db, "-v", "ON_ERROR_STOP=1", "-tAc", sql],
               env=dict(os.environ, LD_LIBRARY_PATH=LIB))


def pack_probes():
    with tempfile.TemporaryDirectory(prefix="coord-r6-pack-") as name:
        temp = Path(name)
        providers = temp / "providers"
        providers.mkdir()
        shutil.copyfile("/bin/true", providers / "terraform-provider-probe")
        pack = temp / "pack"
        tool = ROOT / "deploy/platform/runtime/build-pack.py"
        r = run(["python3", tool, "--candidate", "--coder", "/bin/true", "--terraform",
                 "/bin/true", "--providers", providers, "--output", pack])
        record("W1-reject-non-Coder-ELF", r.returncode != 0,
               {"exit": r.returncode, "input": "/bin/true is not an official Coder artifact"})
        if not pack.exists():
            return
        record("W1-pack-contains-helper", (pack / "bin/lab-policy-helper").exists(),
               {"bin": sorted(p.name for p in (pack / "bin").iterdir())})
        rc = (pack / "terraformrc").read_text()
        record("W1-mirror-matches-candidate-mount", '"/opt/lab/runtime/providers"' in rc,
               {"candidate_mount": "/opt/lab/runtime", "terraformrc": rc.strip()})
        (pack / "providers/terraform-provider-probe").chmod(0o644)
        r = run(["python3", tool, "--verify", pack])
        record("W1-verify-detects-provider-not-executable", r.returncode != 0,
               {"verify_exit_after_chmod_0644": r.returncode})
        (pack / "terraformrc").write_text("provider_installation { direct {} }\n")
        r = run(["python3", tool, "--verify", pack])
        record("W1-verify-detects-terraformrc-change", r.returncode != 0,
               {"verify_exit_after_replacing_config": r.returncode})
        docker = (pack / "Dockerfile").read_text()
        record("W1-image-checksum-paths-exist",
               "COPY bin/coder /usr/local/share/lab-runtime/bin/coder" in docker,
               {"checksum_cwd": "/usr/local/share/lab-runtime", "sum_entry": "bin/coder",
                "copy_destination": "/usr/local/bin/coder"})


def config_probes():
    mod = load("r6_validator", ROOT / "deploy/candidate-config/validate_candidate.py")
    cfg = yaml.safe_load((ROOT / "deploy/candidate-config/candidate.example.yaml").read_text())
    cfg.update(environment="candidate", production_ready=True)
    try:
        mod.validate(cfg, for_render=True)
        accepted, error = True, ""
    except mod.Invalid as exc:
        accepted, error = False, str(exc)
    record("W2-reject-unchanged-synthetic-identities", not accepted,
           {"accepted_after_only_toggling_flags": accepted, "error": error})
    matched = copy.deepcopy(cfg)
    matched["coder"].update(internal_url="http://coder.lab-coder-official.svc.cluster.local:3000",
                            port=3000, access_url="https://coder-candidate.lab.internal",
                            app_hostname="*.apps.coder-candidate.lab.internal",
                            allowed_origins=["https://coder-candidate.lab.internal"])
    try:
        mod.validate(matched, for_render=True)
        error = ""
    except mod.Invalid as exc:
        error = str(exc)
    record("W2-accept-consistent-W3-W4-public-inputs", not error, {"error": error})
    with tempfile.TemporaryDirectory(prefix="coord-r6-config-") as name:
        mod.render(cfg, name)
        env = dict(line.split("=", 1) for line in (Path(name) / "policy.env").read_text().splitlines())
        required = ["LAB_POLICY_CODER_TOKEN", "LAB_POLICY_BOOTSTRAP_ADMIN", "LAB_POLICY_CODER_PORT",
                    "LAB_POLICY_CODER_SERVICE", "LAB_POLICY_INTERNAL_LISTEN", "LAB_POLICY_PUBLIC_LISTEN"]
        record("W2-render-complete-runtime-inputs", all(k in env for k in required),
               {"missing": [k for k in required if k not in env]})
        db = "coord_r6_" + uuid.uuid4().hex[:12]
        created = psql("CREATE DATABASE " + db)
        if created.returncode:
            raise RuntimeError(created.stderr)
        try:
            migrations = ROOT / "services/lab-policy/migrations"
            for path in sorted(migrations.glob("*.sql")):
                r = psql(path.read_text(), db)
                if r.returncode:
                    raise RuntimeError(r.stderr)
            quoted = copy.deepcopy(cfg)
            quoted["pools"]["cpu"]["display_name"] = "Lab's CPU"
            mod.validate(quoted, for_render=True)
            mod.render(quoted, name)
            r = psql((Path(name) / "seed.sql").read_text(), db)
            record("W2-rendered-seed-handles-display-name-apostrophe", r.returncode == 0,
                   {"psql_exit": r.returncode, "error": r.stderr.strip()[:220]})
            restore = load("r6_db_verify", ROOT / "services/lab-policy/scripts/verify-candidate-db.py")
            r = psql(restore.SEED_SQL, db)
            if r.returncode:
                raise RuntimeError(r.stderr)
            os.environ["LD_LIBRARY_PATH"] = LIB
            os.environ["PATH"] = str(PG) + os.pathsep + os.environ["PATH"]
            dsn = f"postgres://labpolicy@127.0.0.1:55432/{db}?sslmode=disable"
            uid = "11111111-1111-4111-8111-111111111111"
            for label, sql in [
                ("admin-membership", f"INSERT INTO platform_admins(coder_user_id) VALUES ('{uid}')"),
                ("budget", f"INSERT INTO budgets(coder_user_id,cpu_millicores) VALUES ('{uid}',1000)"),
                ("binding-template-id", "UPDATE workspace_bindings SET template_id='77777777-7777-4777-8777-777777777777'"),
                ("reserved-GPU", "UPDATE ledger SET reserved_gpu_standard=1"),
            ]:
                before = restore.snapshot(dsn)
                r = psql(sql, db)
                if r.returncode:
                    raise RuntimeError(r.stderr)
                problems = restore.compare(before, restore.snapshot(dsn))
                record("W2-restore-detects-" + label, bool(problems),
                       {"detected_tables": [p["table"] for p in problems]})
        finally:
            r = psql("DROP DATABASE " + db + " WITH (FORCE)")
            if r.returncode:
                raise RuntimeError(r.stderr)


def coder_probes():
    base = ROOT / "deploy/coder-candidate"
    with tempfile.TemporaryDirectory(prefix="coord-r6-coder-") as name:
        temp = Path(name)
        text = (base / "inputs.example.env").read_text().replace(
            "REPLACE_WITH_VERIFIED_DIGEST", "16d20b8bdda73cda5eb5f00d3992dc1a18f797f41422099761a798756dfdcc74")
        inputs = temp / "inputs.env"
        inputs.write_text(text)
        rendered = temp / "candidate.yaml"
        r = run(["sh", base / "render.sh", "--inputs", inputs, "--out", rendered])
        record("W3-offline-render", r.returncode == 0, {"exit": r.returncode})
        if r.returncode:
            return
        objects = list(yaml.safe_load_all(rendered.read_text()))
        config = next(o for o in objects if o["kind"] == "ConfigMap")["data"]
        deployment = next(o for o in objects if o["kind"] == "Deployment")
        env = {k: v for k, v in os.environ.items() if not k.startswith("CODER_")}
        env.update(CODER_WILDCARD_ACCESS_URL=config["CODER_WILDCARD_ACCESS_URL"])
        r = run([CODER, "server", "--http-address", "127.0.0.1:" + str(port()),
                 "--access-url", "http://127.0.0.1:39999", "--provisioner-daemons", "0",
                 "--postgres-url", "postgres://synthetic@127.0.0.1:1/synthetic?sslmode=disable"], env=env)
        output = r.stdout + r.stderr
        record("W3-official-Coder-accepts-wildcard-input", "must not contain" not in output and "wildcard" not in output.lower(),
               {"exit": r.returncode, "error": output.strip()[-600:]})
        inputs.write_text(text.replace("sha256:16d20b8bdda73cda5eb5f00d3992dc1a18f797f41422099761a798756dfdcc74", "sha256:xyz"))
        r = run(["sh", base / "render.sh", "--check-inputs", "--inputs", inputs])
        record("W3-reject-malformed-OCI-digest", r.returncode != 0, {"exit": r.returncode})
        labels = deployment["spec"]["template"]["metadata"]["labels"]
        record("W3-Coder-label-matches-workspace-network-policy", labels.get("app") == "coder",
               {"candidate_labels": labels, "runtime_selector": {"app": "coder"}})
        record("W3-helper-URL-configured", "LAB_POLICY_INTERNAL_URL" in config,
               {"config_keys": sorted(config)})


def portal_probes(nginx):
    dist = ROOT / "web/lab-portal/dist"
    if not (dist / "index.html").exists():
        raise RuntimeError("build portal first")
    if nginx:
        with tempfile.TemporaryDirectory(prefix="coord-r6-nginx-") as name:
            temp = Path(name)
            root = temp / "html"
            # Exact Dockerfile layout: COPY dist/ /usr/share/nginx/html/.
            shutil.copytree(dist, root)
            server_port = port()
            conf = (ROOT / "deploy/lab-portal-candidate/nginx.conf").read_text()
            conf = conf.replace("include /etc/nginx/mime.types;", "types { text/html html; application/javascript js; text/css css; }")
            conf = conf.replace("/usr/share/nginx/html", str(root)).replace("listen 8080;", f"listen 127.0.0.1:{server_port};")
            conf = conf.replace("/tmp/", str(temp) + "/").replace("/dev/stderr", str(temp / "error.log")).replace("/dev/stdout", str(temp / "access.log"))
            path = temp / "nginx.conf"
            path.write_text(conf)
            proc = subprocess.Popen([str(nginx), "-c", str(path), "-p", str(temp), "-g", "daemon off; master_process off;"],
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                def status(url):
                    try:
                        with OPENER.open(f"http://127.0.0.1:{server_port}" + url, timeout=2) as response:
                            return response.status
                    except urllib.error.HTTPError as exc:
                        return exc.code
                for _ in range(50):
                    try:
                        if status("/healthz") == 200:
                            break
                    except OSError:
                        pass
                    time.sleep(0.1)
                record("W4-nginx-healthz", status("/healthz") == 200, {"status": status("/healthz")})
                asset = next((dist / "assets").glob("*.js"))
                for url in ["/lab/", "/lab/resources", "/lab/assets/" + asset.name]:
                    st = status(url)
                    record("W4-nginx-serves-" + url, st == 200, {"status": st})
            finally:
                proc.terminate()
                proc.wait(timeout=5)
    env = dict(os.environ, VITE_CODER_ACCESS_URL="https://release-probe.invalid",
               VITE_CODER_APP_HOSTNAME="*.apps.release-probe.invalid", VITE_PORTAL_ENV="production")
    tool = ROOT / "deploy/lab-portal-candidate/scripts/package-release.mjs"
    release = ROOT / "target/lab-portal-release"
    # The product packager replaces this directory. Preserve any pre-existing
    # release and remove only the negative-test artifact created by this probe.
    with tempfile.TemporaryDirectory(prefix="coord-r6-release-backup-") as name:
        backup = Path(name) / "release"
        if release.exists():
            shutil.move(str(release), str(backup))
        try:
            r = run([NODE, tool], cwd=ROOT, env=env)
            built_contains = any(b"release-probe.invalid" in p.read_bytes() for p in dist.rglob("*.js"))
            record("W4-package-rejects-mismatched-build-config", r.returncode != 0 or built_contains,
                   {"package_exit": r.returncode, "bundle_contains_manifest_hostname": built_contains})
            env.update(VITE_CODER_ACCESS_URL="REPLACE_ME", VITE_CODER_APP_HOSTNAME="REPLACE_ME")
            r = run([NODE, tool], cwd=ROOT, env=env)
            record("W4-package-rejects-public-placeholders", r.returncode != 0, {"package_exit": r.returncode})
        finally:
            if release.exists():
                shutil.rmtree(release)
            if backup.exists():
                shutil.move(str(backup), str(release))


def main():
    global ROOT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--section", choices=["all", "pack", "config", "coder", "portal"], default="all")
    parser.add_argument("--nginx", type=Path)
    args = parser.parse_args()
    ROOT = args.repo.resolve()
    for section, callback in [("pack", pack_probes), ("config", config_probes),
                              ("coder", coder_probes), ("portal", lambda: portal_probes(args.nginx))]:
        if args.section in ("all", section):
            callback()
    out = ROOT / "target/review-round6"
    out.mkdir(parents=True, exist_ok=True)
    (out / ("probes-" + args.section + ".json")).write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"passed": sum(r["passed"] for r in RESULTS), "failed": sum(not r["passed"] for r in RESULTS)}))
    return 1 if any(not r["passed"] for r in RESULTS) else 0


if __name__ == "__main__":
    raise SystemExit(main())
