"""Local synthetic Kubernetes and Coder HTTP sources for the real Lab services."""
from http.server import BaseHTTPRequestHandler
import json
import time

OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
WS = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
FOREIGN_WS = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
STOPPED_WS = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
ADVANCED = "33333333-3333-4333-8333-333333333333"
SESSION = "synthetic-r5-integration-session"
ADMIN_SESSION = "synthetic-r5-integration-admin"
ADVANCED_SESSION = "synthetic-r5-integration-advanced"
READ_TOKEN = "synthetic-r5-resource-read-token-0001"
ACCESS_URL = "https://coder.lab.internal"
APP_HOSTNAME = "*.apps.lab.internal"
STATE = {"telemetry": True, "cpu": "125000000n", "workspace": "running"}


def now(offset=0):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + offset))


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
    name = "review-stopped" if workspace_id == STOPPED_WS else "review-training"
    return {"id": workspace_id, "owner_id": OTHER if workspace_id == FOREIGN_WS else OWNER,
        "owner_name": "review-admin" if workspace_id == FOREIGN_WS else "alice", "name": name,
        "latest_build": {"id": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "status": "stopped" if workspace_id == STOPPED_WS else STATE["workspace"],
        "resources": [{"agents": [{"id": "dddddddd-dddd-4ddd-8ddd-dddddddddddd", "name": "main",
        "status": "connected", "apps": [{"slug": slug, "subdomain": subdomain, "health": "healthy",
        "sharing_level": "owner", "subdomain_name": "jupyterlab--" + name + "--alice" if subdomain else ""}
        for slug, subdomain in [("jupyterlab", True), ("code-server", False)]]}]}]}}


class Coder(Source):
    def do_GET(self):
        profiles = {SESSION: (OWNER, "alice"), ADMIN_SESSION: (OTHER, "review-admin"),
                    ADVANCED_SESSION: (ADVANCED, "review-advanced")}
        profile = profiles.get(self.headers.get("Coder-Session-Token"))
        if profile is None:
            return self.reply({}, 401)
        if self.path.startswith("/api/v2/users/me"):
            return self.reply({"id": profile[0], "username": profile[1], "status": "active"})
        if self.path.startswith("/api/v2/users/"):
            identity = self.path.rsplit("/", 1)[-1]
            for user_id, username in profiles.values():
                if user_id == identity:
                    return self.reply({"id": user_id, "username": username, "status": "active"})
            return self.reply({}, 404)
        if self.path.startswith("/api/v2/workspaces?"):
            return self.reply({"workspaces": [workspace(), workspace(STOPPED_WS)], "count": 2})
        if self.path.startswith("/api/v2/workspaces/"):
            identity = self.path.rsplit("/", 1)[-1]
            return self.reply(workspace(identity))
        return self.reply({}, 404)
