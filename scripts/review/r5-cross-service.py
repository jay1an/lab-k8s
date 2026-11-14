#!/usr/bin/env python3
"""Acceptance only: real Resources + Policy + Coder adapter + browser API client.

Kubernetes/Coder responses are localhost HTTP fakes. PostgreSQL is an isolated
random database on the existing user-space test server. No cluster operations.
"""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "target/review-round5/cross-service"
GO = "/home/jay1an/coder/tools/go/bin/go"
NODE = "/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin/node"
PG = Path("/home/jay1an/coder/tmp-pg/pg16/usr/lib/postgresql/16/bin")
LIB = "/home/jay1an/coder/tmp-pg/pg16/usr/lib/x86_64-linux-gnu"
OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
WS = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
FOREIGN_WS = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
SESSION = "synthetic-r5-integration-session"
READ_TOKEN = "synthetic-r5-resource-read-token-0001"
STATE = {"telemetry": True, "cpu": "125000000n", "workspace": "running"}
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def now(offset=0):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + offset))


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def psql(sql):
    env = dict(os.environ, LD_LIBRARY_PATH=LIB)
    return subprocess.run([str(PG / "psql"), "-h", "127.0.0.1", "-p", "55432", "-U", "labpolicy",
                           "-d", "postgres", "-tAc", sql], env=env, check=True, capture_output=True)


class Source(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, value, status=200):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Kube(Source):
    def do_GET(self):
        if self.path.startswith("/api/v1/nodes"):
            return self.reply({"items": [{"metadata": {"name": "compute-review-01", "creationTimestamp": now(-86400),
                "labels": {"lab.example/role": "compute", "lab.example/gpu-model": "Tesla-T4"}},
                "spec": {}, "status": {"capacity": {"cpu": "8", "memory": "32Gi", "nvidia.com/gpu": "2"},
                "allocatable": {"cpu": "7500m", "memory": "30Gi", "nvidia.com/gpu": "2"},
                "conditions": [{"type": "Ready", "status": "True"}]}}]})
        if self.path.startswith("/api/v1/pods"):
            return self.reply({"items": [{"spec": {"nodeName": "compute-review-01", "containers": [
                {"name": "workspace", "resources": {"requests": {"cpu": "1000m", "memory": "1Gi", "nvidia.com/gpu": "1"}}}]},
                "status": {"phase": "Running"}}]})
        if self.path.startswith("/apis/metrics.k8s.io"):
            return self.reply({"items": [{"metadata": {"name": "compute-review-01"}, "timestamp": now(-2),
                "usage": {"cpu": STATE["cpu"], "memory": "512Mi"}}]})
        if "/configmaps" in self.path:
            if not STATE["telemetry"]:
                return self.reply({}, 403)
            sample = {"observedAt": now(-3), "gpus": [
                {"index": i, "model": "Tesla-T4", "memoryUsedMiB": 1024 if i == 0 else 0,
                 "memoryTotalMiB": 15360, "utilization": 0, "allocation": "Allocated" if i == 0 else "Unallocated"}
                for i in range(2)]}
            return self.reply({"items": [{"metadata": {"name": "compute-review-01"}, "data": {"sample": json.dumps(sample)}}]})
        return self.reply({}, 404)


def workspace(workspace_id=WS):
    return {"id": workspace_id, "owner_id": OTHER if workspace_id == FOREIGN_WS else OWNER,
        "owner_name": "bob" if workspace_id == FOREIGN_WS else "alice", "name": "review-training",
        "latest_build": {"id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "status": STATE["workspace"],
        "resources": [{"agents": [{"id": "dddddddd-dddd-4ddd-8ddd-dddddddddddd", "name": "main",
        "status": "connected", "apps": [{"slug": slug, "subdomain": subdomain, "health": "healthy",
        "sharing_level": "owner", "subdomain_name": "jupyterlab--review-training--alice" if subdomain else ""}
        for slug, subdomain in [("jupyterlab", True), ("code-server", False)]]}]}]}}


class Coder(Source):
    def do_GET(self):
        if self.headers.get("Coder-Session-Token") != SESSION:
            return self.reply({}, 401)
        if self.path.startswith("/api/v2/users/"):
            return self.reply({"id": OWNER, "username": "alice", "status": "active"})
        if self.path.startswith("/api/v2/workspaces?"):
            return self.reply({"workspaces": [workspace()], "count": 1})
        if self.path.startswith("/api/v2/workspaces/"):
            identity = self.path.rsplit("/", 1)[-1]
            return self.reply(workspace(identity))
        return self.reply({}, 404)


def get(url, auth=None, internal=False):
    headers = {}
    if auth:
        headers["Authorization" if internal else "Cookie"] = "Bearer " + auth if internal else "coder_session_token=" + auth
    try:
        with OPEN(urllib.request.Request(url, headers=headers), timeout=10) as response:
            raw = response.read()
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                body = {"plain_text": raw.decode()}
            return response.status, body
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    processes, servers, logs, results = [], [], [], {}
    database = "r5review_" + os.urandom(5).hex()
    psql("CREATE DATABASE " + database)
    try:
        for handler in (Kube, Coder):
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            servers.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()
        kube_port, coder_port = [server.server_port for server in servers]
        resource_port, public_port, internal_port = port(), port(), port()
        for service in ("lab-resources", "lab-policy"):
            args = [GO, "build", "-o", str(OUT / service)] + (["."] if service == "lab-resources" else ["./cmd/lab-policy"])
            subprocess.run(args, cwd=ROOT / "services" / service, check=True)
        token_file = OUT / "synthetic-sa-token"
        token_file.write_text("synthetic-kube-read-token")
        token_file.chmod(0o600)
        resource_env = dict(os.environ, LAB_RESOURCES_LISTEN=f"127.0.0.1:{resource_port}",
            LAB_RESOURCES_READ_TOKEN=READ_TOKEN, KUBERNETES_API=f"http://127.0.0.1:{kube_port}",
            KUBERNETES_TOKEN_FILE=str(token_file), KUBERNETES_CA_FILE="/etc/ssl/certs/ca-certificates.crt")
        policy_env = dict(os.environ, LAB_POLICY_DATABASE_URL=f"postgres://labpolicy@127.0.0.1:55432/{database}?sslmode=disable",
            LAB_POLICY_PUBLIC_LISTEN=f"127.0.0.1:{public_port}", LAB_POLICY_INTERNAL_LISTEN=f"127.0.0.1:{internal_port}",
            LAB_POLICY_CODER_URL=f"http://127.0.0.1:{coder_port}", LAB_POLICY_CODER_TOKEN=SESSION,
            LAB_POLICY_CODER_ACCESS_URL="https://coder.lab.internal", LAB_POLICY_CODER_APP_HOSTNAME="*.apps.lab.internal",
            LAB_POLICY_RESOURCES_URL=f"http://127.0.0.1:{resource_port}", LAB_POLICY_RESOURCES_TOKEN=READ_TOKEN,
            LAB_POLICY_CSRF_KEY="synthetic-review-csrf-0123456789abcdef", LAB_POLICY_SERVICE_TOKENS="runtime:" + "r" * 32)
        for service, env, service_port in [("lab-resources", resource_env, resource_port), ("lab-policy", policy_env, public_port)]:
            log = open(OUT / (service + ".log"), "w")
            logs.append(log)
            process = subprocess.Popen([str(OUT / service)], env=env, stdout=log, stderr=subprocess.STDOUT)
            processes.append(process)
            for _ in range(100):
                try:
                    if get(f"http://127.0.0.1:{service_port}/healthz")[0] == 200:
                        break
                except Exception:
                    pass
                time.sleep(0.05)
            else:
                raise RuntimeError(service + " did not become healthy")

        base = f"http://127.0.0.1:{public_port}/api/v2/lab/platform"
        internal = f"http://127.0.0.1:{resource_port}/internal/v1/resources/snapshot"
        for label, path, expected in [("resources", "/resources/snapshot", 200), ("workspaces", "/workspaces", 200),
            ("connections", f"/workspaces/{WS}/connections", 200), ("foreign_owner", f"/workspaces/{FOREIGN_WS}/connections", 404),
            ("invalid_cursor", "/workspaces?cursor=invalid-cursor", 400)]:
            status, body = get(base + path, SESSION)
            results[label] = {"actual": status, "expected": expected}
            (OUT / (label + ".json")).write_text(json.dumps(body, indent=2))
            if label == "resources":
                summary = body.get("summary", {})
                source_states = body.get("sources", {})
                known = status == 200 and summary.get("physical_gpu_count") == 2
                known &= summary.get("allocated", {}).get("gpu_cards") == 1 if summary.get("allocated") else False
                known &= summary.get("usage", {}).get("cpu_millis") == 125 if summary.get("usage") else False
                known &= len(source_states) == 4 and all(
                    source.get("status") == "fresh" and source.get("observed_at") and source.get("fresh_until")
                    for source in source_states.values())
                results["healthy_resource_values"] = {"actual": bool(known), "expected": True}

        # Compile only the actual existing client; do not replace it with a fetch stub.
        entry = OUT / "live-api-entry.ts"
        entry.write_text("import { LiveApi } from " + json.dumps(str(ROOT / "web/lab-portal/src/api/client.ts")) + ";\n" +
            "const original=globalThis.fetch;globalThis.fetch=(input,init={})=>{const h=new Headers(init.headers);h.set('Cookie','coder_session_token=" + SESSION + "');return original(input,{...init,headers:h})};\n" +
            "const api=new LiveApi(" + json.dumps(base) + ");const output={};for(const [name,fn] of [['resources',()=>api.getResourceSnapshot()],['workspaces',()=>api.listMyWorkspaces()],['connections',()=>api.getWorkspaceConnections('" + WS + "')]]){try{await fn();output[name]={ok:true}}catch(e){output[name]={ok:false,status:e.status,code:e.code}}}console.log(JSON.stringify(output));\n")
        bundle = OUT / "live-api.mjs"
        build = "require('esbuild').buildSync(" + json.dumps({"entryPoints": [str(entry)], "outfile": str(bundle), "bundle": True, "platform": "node", "format": "esm"}) + ")"
        subprocess.run([NODE, "-e", build], cwd=ROOT / "web/lab-portal", check=True)
        run = subprocess.run([NODE, str(bundle)], check=True, capture_output=True, text=True)
        results["live_api_normal"] = json.loads(run.stdout)
        results["anonymous"] = {"actual": get(base + "/resources/snapshot")[0], "expected": 401}

        from jsonschema import Draft202012Validator, FormatChecker
        contract = json.loads((ROOT / "contracts/portal-resources-access.v1.2.openapi.json").read_text())
        for label, schema in [("workspaces", "WorkspaceList"), ("connections", "WorkspaceConnections")]:
            doc = {"components": contract["components"], "$ref": "#/components/schemas/" + schema}
            Draft202012Validator(doc, format_checker=FormatChecker()).validate(json.loads((OUT / (label + ".json")).read_text()))
        results["workspace_connection_schema"] = "PASS"
        if results["resources"]["actual"] == 200:
            doc = {"components": contract["components"], "$ref": "#/components/schemas/ResourceSnapshot"}
            Draft202012Validator(doc, format_checker=FormatChecker()).validate(json.loads((OUT / "resources.json").read_text()))

        # Read the actual producer rather than a stand-in returning the shared example.
        status, snapshot = get(internal, READ_TOKEN, True)
        (OUT / "actual-w1.json").write_text(json.dumps(snapshot, indent=2))
        results["w1_gpu_source"] = snapshot["sources"]["gpu_telemetry"]
        STATE["cpu"] = "123456789n"
        _, snapshot = get(internal, READ_TOKEN, True)
        results["nonintegral_millicpu"] = {"usage": snapshot["nodes"][0]["usage"], "expected_cpu_millis": 124}
        STATE["workspace"] = "stopped"
        status, body = get(base + f"/workspaces/{WS}/connections", SESSION)
        results["stopped"] = {"actual": status, "ready_count": sum(item["status"] == "ready" for item in body.get("items", []))}
        STATE["telemetry"] = False
        status, body = get(base + "/resources/snapshot", SESSION)
        results["telemetry_outage"] = {"actual": status, "expected": 200, "source": body.get("sources", {}).get("gpu_telemetry")}

        # Verify the same client also handles the producer's partial-source result.
        run = subprocess.run([NODE, str(bundle)], check=True, capture_output=True, text=True)
        results["live_api_partial_sources"] = json.loads(run.stdout)
        (OUT / "results.json").write_text(json.dumps(results, indent=2))
        print(json.dumps(results, indent=2))
        failed = any(v.get("actual") != v["expected"] for v in results.values() if isinstance(v, dict) and "expected" in v)
        measured_usage = results["nonintegral_millicpu"]["usage"]
        failed |= measured_usage is None or measured_usage.get("cpu_millis") != 124
        return 1 if failed else 0
    finally:
        for process in processes:
            process.send_signal(signal.SIGTERM)
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for server in servers:
            server.shutdown()
            server.server_close()
        for log in logs:
            log.close()
        psql("DROP DATABASE IF EXISTS " + database + " WITH (FORCE)")


if __name__ == "__main__":
    raise SystemExit(main())
