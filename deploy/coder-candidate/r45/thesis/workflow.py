#!/usr/bin/env python3
"""Isolated thesis submission workflow reference server.
This is an executable contract for Nextcloud groupfolders permissions; it is NOT
the production archive watcher. Students see only their own folder; teachers
list all and explicitly confirm a copy into a separate receive directory.
"""
import argparse, fcntl, hashlib, html, json, os, shutil, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, unquote

def load_users(path):
    return json.loads(Path(path).read_text())

def can_student(u): return "/lab-students" in u.get("groups", []) or "/lab-teachers" in u.get("groups", [])
def is_teacher(u): return "/lab-teachers" in u.get("groups", [])
def is_admin(u): return "/lab-nextcloud-admins" in u.get("groups", []) or "admin" in u.get("groups", [])

def safe_parts(path):
    parts = [unquote(p) for p in path.split("/") if p]
    if any(p in (".", "..") or "\\" in p for p in parts): raise ValueError("invalid path")
    return parts

def file_digest(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
    return h.hexdigest()

class Handler(BaseHTTPRequestHandler):
    server_version = "LabThesis/1"
    def log_message(self, *a): pass
    def root(self): return Path(self.server.data)
    def users(self): return load_users(self.server.users_path)
    def auth(self):
        h = self.headers.get("Authorization", "")
        tok = h[7:] if h.startswith("Bearer ") else ""
        return tok, self.users().get(tok)
    def send(self, code, body=b"", ctype="text/plain; charset=utf-8"):
        if isinstance(body, str): body = body.encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def forbidden(self, msg="forbidden"): self.send(403, json.dumps({"error": msg}))
    def handle_any(self):
        tok, user = self.auth()
        if not user: return self.send(401, json.dumps({"error":"authentication required"}))
        u = urlparse(self.path).path
        if self.command == "GET" and u == "/":
            return self.send(200, "<html><body><h1>Lab Thesis</h1><a href='/theses'>My submissions</a> <a href='/teacher'>Teacher review</a></body></html>", "text/html")
        if u == "/theses" and self.command == "GET":
            if not can_student(user): return self.forbidden()
            return self.web_list(user)
        if u == "/teacher" and self.command == "GET":
            if not is_teacher(user): return self.forbidden()
            return self.teacher_list(user)
        if u.startswith("/teacher/") and u.endswith("/archive") and self.command == "POST":
            if not is_teacher(user): return self.forbidden()
            return self.archive(user, safe_parts(u[len("/teacher/"):-len("/archive")]))
        if u.startswith("/dav/theses"):
            return self.dav(user, safe_parts(u[len("/dav/theses"):]))
        if u.startswith("/share"):
            return self.forbidden("sharing disabled")
        return self.send(404, json.dumps({"error":"not found"}))
    do_GET = do_POST = do_PUT = do_DELETE = do_MOVE = do_COPY = do_MKCOL = do_PROPFIND = do_LOCK = do_UNLOCK = handle_any
    def dav(self, user, parts):
        teacher = is_teacher(user)
        if not (can_student(user) or teacher): return self.forbidden()
        if self.command in ("DELETE", "MOVE", "COPY", "MKCOL", "LOCK", "UNLOCK"):
            return self.forbidden("operation not allowed")
        if not teacher:
            own = user["id"]
            if not parts:
                if self.command == "PROPFIND": return self.prop([own])
                return self.forbidden()
            if parts[0] != own: return self.forbidden()
        base = self.root() / "theses"
        if self.command == "PROPFIND":
            if not parts: return self.prop(sorted(p.name for p in (base.iterdir() if base.exists() else []) if p.is_dir()))
            if len(parts) == 1:
                d = base / parts[0]
                if not d.is_dir(): return self.send(404, "")
                return self.prop(sorted(p.name for p in d.iterdir() if p.is_file()), prefix=parts[0]+"/")
            return self.send(404, "")
        if self.command == "PUT":
            if teacher or len(parts) != 2: return self.forbidden("student may upload only into own folder")
            name = parts[1]
            if name.startswith(".") or "/" in name: return self.forbidden("invalid filename")
            if name == "MANIFEST.json": return self.send(409, json.dumps({"error":"reserved filename; rename before submission"}))
            if int(self.headers.get("Content-Length", "0")) > 50 * 1024 * 1024: return self.send(413, "")
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            d = base / parts[0]; d.mkdir(parents=True, exist_ok=True)
            target = d / name
            if target.exists():
                if target.is_file() and target.read_bytes() == body: return self.send(204, "")
                return self.send(409, json.dumps({"error":"name conflict; original preserved"}))
            target.write_bytes(body); return self.send(201, "")
        if self.command == "GET":
            if len(parts) != 2: return self.send(404, "")
            f = base / parts[0] / parts[1]
            if not f.is_file(): return self.send(404, "")
            return self.send(200, f.read_bytes(), "application/octet-stream")
        return self.send(405, "")
    def prop(self, names, prefix=""):
        rows = "".join(f"<d:href>/dav/theses/{html.escape(prefix+x)}</d:href>" for x in names)
        body = f'<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">{rows}</d:multistatus>'
        return self.send(207, body, "application/xml")
    def files_for(self, uid): return sorted(p.name for p in (self.root()/"theses"/uid).glob("*") if p.is_file())
    def web_list(self, user):
        files = "".join(f"<li>{html.escape(x)}</li>" for x in self.files_for(user["id"]))
        self.send(200, f"<html><body><h1>我的论文</h1><ul>{files}</ul></body></html>", "text/html")
    def teacher_list(self, user):
        base = self.root()/"theses"; rows = []
        for d in sorted(base.iterdir()) if base.exists() else []:
            if d.is_dir(): rows.append(f"<li>{html.escape(d.name)}: {len(self.files_for(d.name))} files</li>")
        self.send(200, f"<html><body><h1>待归档论文</h1><ul>{''.join(rows)}</ul></body></html>", "text/html")
    def archive(self, user, parts):
        if len(parts) != 1: return self.send(404, "")
        owner = parts[0]; src = self.root()/"theses"/owner
        names = self.files_for(owner)
        if not names: return self.send(409, json.dumps({"error":"no submission"}))
        if "MANIFEST.json" in names: return self.send(409, json.dumps({"error":"reserved filename; rename before submission"}))
        recv_parent = self.root()/"archive-receive"; recv_parent.mkdir(parents=True, exist_ok=True)
        recv = recv_parent/owner
        lock_path = recv_parent/(".%s.lock" % owner)
        try:
            lf = open(lock_path, "w")
        except OSError:
            return self.send(503, json.dumps({"error":"archive receive unavailable; retry"}))
        with lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            # Writer snapshots exactly the files listed at this point; additions
            # after this confirmation become a different, unfrozen version.
            snapshot = [(n, (src/n).read_bytes()) for n in names]
            manifest = {"owner_id": owner, "files": [{"name": n, "sha256": hashlib.sha256(b).hexdigest()} for n, b in snapshot],
                        "archived_by": user["id"], "state": "QUEUED_FOR_WATCHER", "immutable_submission": False}
            payload = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
            if recv.exists():
                same = True
                for n, b in snapshot:
                    f = recv/n
                    if not f.is_file() or f.read_bytes() != b: same = False; break
                old = json.loads((recv/"MANIFEST.json").read_bytes()) if (recv/"MANIFEST.json").is_file() else {}
                if same and old.get("files") == manifest["files"] and old.get("state") == manifest["state"]:
                    return self.send(200, json.dumps({"status":"duplicate"}))
                return self.send(409, json.dumps({"error":"submission changed after first batch; first batch preserved"}))
            tmp = Path(tempfile.mkdtemp(prefix=".incoming-"+owner+"-", dir=recv_parent))
            try:
                for n, b in snapshot:
                    (tmp/n).write_bytes(b)
                (tmp/"MANIFEST.json").write_bytes(payload)
                os.rename(tmp, recv)
                return self.send(202, json.dumps({"status":"queued_for_watcher","batch":"first"}))
            except OSError:
                shutil.rmtree(tmp, ignore_errors=True)
                return self.send(503, json.dumps({"error":"archive receive unavailable; retry"}))
            finally:
                try: fcntl.flock(lf, fcntl.LOCK_UN)
                except OSError: pass
    def do_GET(self): self.handle_any()

def main():
    p=argparse.ArgumentParser(); p.add_argument("--data",required=True); p.add_argument("--users",required=True); p.add_argument("--port",type=int,default=0); p.add_argument("--listen",default="127.0.0.1")
    a=p.parse_args(); s=ThreadingHTTPServer((a.listen,a.port),Handler); s.data=a.data; s.users_path=a.users
    print(s.server_address[1], flush=True)
    s.serve_forever()

if __name__=="__main__": main()
