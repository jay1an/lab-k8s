#!/usr/bin/env python3
"""Minimal Coder API stub for the user-space round-four integration test."""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

import json as _json
MAPPING, PORT = _json.loads(sys.argv[1]), int(sys.argv[2])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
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
        body = json.dumps({"id": user_id, "username": "user", "status": "active"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
