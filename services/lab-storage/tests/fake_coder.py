#!/usr/bin/env python3
"""Minimal Coder API stub for the user-space round-four integration test."""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

import json as _json
MAPPING, PORT = _json.loads(sys.argv[1]), int(sys.argv[2])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if os.environ.get("LAB_REVIEW_RUNTIME") == "1" and self.path.startswith(("/api/v2/workspaces/", "/api/v2/workspacebuilds/")):
            return self.review_build()
        if self.path.split("?")[0] != "/api/v2/users/me":
            self.send_response(404)
            self.end_headers()
            return
        token = self.headers.get("Coder-Session-Token", "")
        user_id = MAPPING.get(token)
        if not user_id:
            self.send_response(401)
            self.end_headers()
            return
        body = json.dumps({"id": user_id, "username": "user-" + user_id[:8], "status": "active"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def review_build(self):
        # Explicit user-space fixtures for the coordinator's cross-service test.
        if self.headers.get("Coder-Session-Token") != "integration-coder-token-000000000000":
            self.send_response(401); self.end_headers(); return
        owner = "88888888-8888-4888-8888-888888888888"
        cases = {
            "b1111111-1111-4111-8111-111111111111": ("99999999-9999-4999-8999-999999999999", False),
            "b2222222-2222-4222-8222-222222222222": ("a1111111-1111-4111-8111-111111111111", False),
            "b3333333-3333-4333-8333-333333333333": ("a2222222-2222-4222-8222-222222222222", True),
            "b4444444-4444-4444-8444-444444444444": ("99999999-9999-4999-8999-999999999999", False),
        }
        parts = self.path.split("/")
        key = parts[4]
        value = None
        if parts[3] == "workspaces":
            for workspace, gpu in cases.values():
                if workspace == key:
                    value = {"id": key, "owner_id": owner, "template_id": "00000000-0000-0000-0000-000000000002" if gpu else "00000000-0000-0000-0000-000000000001", "name": "review-workspace"}
        elif key in cases:
            workspace, gpu = cases[key]
            if self.path.endswith("/parameters"):
                value = [{"name": n, "value": v} for n, v in [("cpu", "1"), ("memory", "1"), ("gpu_count", "1" if gpu else "0"), ("scratch_gib", "0")]]
            else:
                value = {"id": key, "workspace_id": workspace, "template_version_id": "ffffffff-ffff-4fff-8fff-ffffffffffff", "transition": "start", "status": "starting"}
        if value is None:
            self.send_response(404); self.end_headers(); return
        body = json.dumps(value).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)


HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
