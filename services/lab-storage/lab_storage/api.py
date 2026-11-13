"""Unix-socket HTTP API with peer-UID and bearer-token authentication.

The service is intentionally not reachable over TCP. Only the platform backend
(W2) may call it, and only with the four accepted request fields. Every request
is bounded in size, and the socket itself is mode 0600 in a root-owned directory.
"""
import hmac
import json
import os
import socket
import socketserver
import struct
import time
from http.server import BaseHTTPRequestHandler

from . import model
from .kube import Conflict, KubeError
from .provisioner import NotFound, ProvisioningError


def _json_body(handler):
    length = handler.headers.get("Content-Length")
    if length is None or not length.isdigit() or int(length) > model.MAX_BODY:
        raise model.RequestError("a bounded Content-Length is required")
    body = handler.rfile.read(int(length))
    if len(body) != int(length):
        raise model.RequestError("request body was truncated")
    return body


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "lab-storage-executor/1"

    def log_message(self, *args):  # never log bodies or headers
        pass

    # ---- plumbing --------------------------------------------------------
    def peer(self):
        if not hasattr(socket, "SO_PEERCRED"):
            return None
        raw = self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        return struct.unpack("3i", raw)

    def authorized(self):
        context = self.server.context
        peer = self.peer()
        if peer is None or peer[1] not in context["allowed_uids"]:
            return False
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return False
        return hmac.compare_digest(header[7:].encode(), context["token"])

    def reply(self, status, payload):
        data = (json.dumps(payload, sort_keys=True) + "\n").encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def send_error(self, code, message=None, explain=None):
        """A client that disconnects mid-request is not a server error."""
        try:
            super().send_error(code, message, explain)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def error(self, status, code, message):
        self.reply(status, {"error": {"code": code, "message": message}})

    def dispatch(self, method):
        if not self.authorized():
            return self.error(403, "ACCESS_DENIED", "request is not authorized")
        path = self.path.split("?", 1)[0]
        try:
            if method == "GET" and path == "/healthz":
                return self.reply(200, {"ok": True, "time": int(time.time())})
            if method == "POST" and path == "/v1/homes":
                body = model.parse_body(_json_body(self))
                return self.reply(200, self.server.context["provisioner"].provision(body))
            if method == "GET" and path.startswith("/v1/homes/"):
                return self.reply(200, self.server.context["provisioner"].status(path[len("/v1/homes/"):]))
            return self.error(404, "NOT_FOUND", "no such endpoint")
        except model.RequestError as error:
            return self.error(400, "INVALID_REQUEST", str(error))
        except Conflict as error:
            return self.error(409, "BINDING_CONFLICT", str(error))
        except NotFound as error:
            return self.error(404, "HOME_NOT_READY", str(error))
        except ProvisioningError as error:
            return self.error(500, "STORAGE_UNAVAILABLE", str(error))
        except KubeError as error:
            return self.error(503, "STORAGE_UNAVAILABLE", str(error))
        except Exception:  # never leak internals or tracebacks over the socket
            return self.error(500, "INTERNAL", "provisioning failed; inspect the service journal")

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def do_PUT(self):
        self.error(405, "METHOD_NOT_ALLOWED", "only GET and POST are accepted")

    do_DELETE = do_PATCH = do_PUT


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path, context):
        if os.path.exists(path):
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                probe.connect(path)
            except OSError:
                os.unlink(path)
            else:
                raise RuntimeError("another executor is already listening")
            finally:
                probe.close()
        self.context = context
        super().__init__(path, Handler)
        os.chmod(path, 0o600)


def read_token(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    st = os.fstat(fd)
    try:
        import stat as stat_module
        if not stat_module.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_mode & 0o077 or st.st_size > 4096:
            raise ValueError("token file must be a private regular file")
        token = os.read(fd, 4097).strip()
    finally:
        os.close(fd)
    if len(token) < 32:
        raise ValueError("token file must contain at least 32 bytes")
    return token


def serve(provisioner, socket_path, token_path, allowed_uids):
    directory = os.path.dirname(socket_path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    context = {"provisioner": provisioner, "token": read_token(token_path),
               "allowed_uids": set(allowed_uids)}
    server = Server(socket_path, context)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
        try:
            os.unlink(socket_path)
        except FileNotFoundError:
            pass
