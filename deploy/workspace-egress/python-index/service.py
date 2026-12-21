#!/usr/bin/env python3
"""Read-through PEP 503 package index for managed workspaces.

The service is a small, auditable cache in front of one trusted HTTPS PEP 503
root. It never accepts a client-supplied URL: file requests are mapped by an
opaque key registered while rewriting a trusted simple page. Every upstream
redirect and every link is restricted to the configured HTTPS host allowlist.
Downloaded artifacts are verified against the sha256 fragment from the simple
page before they become visible to clients.

Only standard-library modules are required so the deployment image has no
package-manager credential or third-party mirror dependency at runtime.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import http.client
import http.server
import json
import os
import pathlib
import re
import ssl
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

MAX_PAGE_BYTES = 8 * 1024 * 1024
CHUNK = 1024 * 1024
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
KEY_RE = re.compile(r"^[0-9a-f]{64}$")
PROJECT_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SAFE_ATTRS = {"data-requires-python", "data-yanked"}


class ServiceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def normalize_project(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def valid_project(name: str) -> bool:
    return bool(PROJECT_RE.fullmatch(name)) and len(name) <= 200


def parse_sha256_fragment(fragment: str) -> str | None:
    try:
        values = urllib.parse.parse_qs(fragment).get("sha256", [])
    except Exception:
        return None
    if len(values) != 1 or not SHA256_RE.fullmatch(values[0]):
        return None
    return values[0]


def allowed_url(url: str, allowed_hosts: set[str]) -> bool:
    if not url or any(ord(c) < 0x21 for c in url):
        return False
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return False
    if parsed.netloc.lower() not in allowed_hosts:
        return False
    return True


class Cache:
    """Small on-disk LRU cache. URL evidence is retained separately from data.

    Evicting a cached artifact never loses the mapping from its opaque key to
    the trusted upstream URL; it only forces a re-fetch (and re-hash) later.
    """

    def __init__(self, root: str, capacity_bytes: int, max_urls: int = 200000):
        if capacity_bytes <= 0 or max_urls <= 0:
            raise ValueError("cache capacity and URL evidence limit must be positive")
        self.root = pathlib.Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "pages").mkdir(exist_ok=True)
        (self.root / "files").mkdir(exist_ok=True)
        (self.root / "tmp").mkdir(exist_ok=True)
        self.capacity = capacity_bytes
        self.max_urls = max_urls
        self.lock = threading.RLock()
        self.index_path = self.root / "index.json"
        self.urls_path = self.root / "urls.json"
        self.index = self._read_json(self.index_path)
        self.urls = self._read_json(self.urls_path)
        if not isinstance(self.index, dict):
            self.index = {}
        if not isinstance(self.urls, dict):
            self.urls = {}

    def _read_json(self, path: pathlib.Path):
        try:
            return json.loads(path.read_text())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise ServiceError(500, f"cache index is unreadable: {exc}")

    def _write_json(self, path: pathlib.Path, value) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(value, sort_keys=True))
        os.replace(tmp, path)

    def register_url(self, key: str, url: str, filename: str, sha256: str) -> None:
        self.register_urls({key: {"url": url, "filename": filename, "sha256": sha256}})

    def register_urls(self, evidence: dict[str, dict], project: str | None = None) -> None:
        """Merge URL evidence in one atomic write, and prune stale project links.

        A project page owns its current link set. Refreshing that page removes
        evidence for links no longer offered by the trusted page. Unchanged
        mappings cause no write at all, which is essential for 500-link pages
        and repeated cache hits.
        """
        normalized: dict[str, dict] = {}
        for key, entry in evidence.items():
            if not KEY_RE.fullmatch(key) or not isinstance(entry, dict):
                raise ServiceError(500, "invalid upstream file registration")
            sha256, url, filename = entry.get("sha256"), entry.get("url"), entry.get("filename")
            # URL trust is checked by the caller against the configured
            # allowlist; this method validates shape and hash.
            if not SHA256_RE.fullmatch(str(sha256)) or not filename or not isinstance(url, str):
                raise ServiceError(500, "invalid upstream file registration")
            normalized[key] = {"url": str(url), "filename": str(filename), "sha256": str(sha256)}
        with self.lock:
            changed = False
            if project is not None:
                for existing_key in list(self.urls):
                    existing = self.urls[existing_key]
                    projects = set(existing.get("projects", []))
                    if project in projects and existing_key not in normalized:
                        projects.discard(project)
                        if projects:
                            existing["projects"] = sorted(projects)
                        else:
                            del self.urls[existing_key]
                        changed = True
            for key, entry in normalized.items():
                projects = set(self.urls.get(key, {}).get("projects", []))
                if project is not None:
                    projects.add(project)
                updated = dict(entry)
                if projects:
                    updated["projects"] = sorted(projects)
                else:
                    updated.pop("projects", None)
                if self.urls.get(key) != updated:
                    self.urls[key] = updated
                    changed = True
            while len(self.urls) > self.max_urls:
                victim = next(iter(self.urls))
                del self.urls[victim]
                changed = True
            if changed:
                self._write_json(self.urls_path, self.urls)

    def entry(self, key: str):
        with self.lock:
            value = self.index.get(key)
            return dict(value) if value else None

    def url_for(self, key: str):
        with self.lock:
            return self.urls.get(key)

    def _total(self) -> int:
        total = 0
        for entry in self.index.values():
            try:
                total += os.path.getsize(self.root / entry["path"])
            except (OSError, KeyError):
                pass
        return total

    def _evict(self, keep: str) -> None:
        while self._total() > self.capacity:
            candidates = [(entry.get("last_used", 0), key) for key, entry in self.index.items() if key != keep]
            if not candidates:
                # The just-written object alone exceeds capacity. It is not
                # useful to keep a cache that cannot hold its largest object.
                entry = self.index.pop(keep, None)
                if entry:
                    try:
                        (self.root / entry["path"]).unlink()
                    except FileNotFoundError:
                        pass
                break
            _, victim = min(candidates)
            entry = self.index.pop(victim, None)
            if entry:
                try:
                    (self.root / entry["path"]).unlink()
                except FileNotFoundError:
                    pass

    def get_path(self, key: str):
        with self.lock:
            entry = self.index.get(key)
            if not entry:
                return None
            path = self.root / entry["path"]
            if not path.is_file():
                self.index.pop(key, None)
                self._write_json(self.index_path, self.index)
                return None
            entry["last_used"] = time.time()
            self._write_json(self.index_path, self.index)
            return path

    def put_bytes(self, key: str, data: bytes, kind: str, path: str) -> pathlib.Path:
        with self.lock:
            if len(data) > self.capacity:
                raise ServiceError(507, "object exceeds configured cache capacity")
            destination = self.root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            tmp = destination.with_suffix(destination.suffix + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, destination)
            self.index[key] = {"path": path, "size": len(data), "kind": kind, "last_used": time.time()}
            self._evict(key)
            self._write_json(self.index_path, self.index)
            return destination

    def put_file(self, key: str, temp_path: pathlib.Path, size: int) -> pathlib.Path:
        with self.lock:
            if size > self.capacity:
                raise ServiceError(507, "artifact exceeds configured cache capacity")
            path = pathlib.Path("files") / key
            destination = self.root / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temp_path, destination)
            self.index[key] = {"path": str(path), "size": size, "kind": "file", "last_used": time.time()}
            self._evict(key)
            self._write_json(self.index_path, self.index)
            return destination

    def temp_path(self) -> pathlib.Path:
        fd, name = tempfile.mkstemp(prefix="download-", dir=self.root / "tmp")
        os.close(fd)
        return pathlib.Path(name)


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_hosts: set[str]):
        super().__init__()
        self.allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urljoin(req.full_url, newurl)
        if not allowed_url(target, self.allowed_hosts):
            raise ServiceError(502, "upstream redirect left the trusted HTTPS source")
        return super().redirect_request(req, fp, code, msg, headers, target)


class Upstream:
    def __init__(self, root: str, allowed_hosts: set[str], ca_file: str | None,
                 retries: int, retry_delay: float, timeout: float, max_artifact_bytes: int):
        if not allowed_url(root, allowed_hosts) or not urllib.parse.urlsplit(root).path.endswith("/simple/"):
            raise ValueError("upstream-root must be an allowed HTTPS URL ending in /simple/")
        if retries < 0 or retry_delay < 0 or timeout <= 0 or max_artifact_bytes <= 0:
            raise ValueError("invalid upstream retry/timeout/size limits")
        self.root = root if root.endswith("/") else root + "/"
        self.allowed_hosts = allowed_hosts
        self.retries = retries
        self.retry_delay = retry_delay
        self.timeout = timeout
        self.max_artifact_bytes = max_artifact_bytes
        context = ssl.create_default_context(cafile=ca_file)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        # Explicit ProxyHandler({}) prevents environment proxy credentials from
        # being sent to a package source or inherited by the service.
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=context),
            SafeRedirectHandler(allowed_hosts),
        )

    def _open(self, url: str, accept: str):
        if not allowed_url(url, self.allowed_hosts):
            raise ServiceError(502, "refusing an untrusted upstream URL")
        last = None
        for attempt in range(self.retries + 1):
            req = urllib.request.Request(url, headers={
                "User-Agent": "lab-python-index/1",
                "Accept": accept,
            })
            try:
                response = self.opener.open(req, timeout=self.timeout)
                final = response.geturl()
                if not allowed_url(final, self.allowed_hosts):
                    response.close()
                    raise ServiceError(502, "upstream final URL is not trusted HTTPS")
                return response
            except ServiceError:
                raise
            except urllib.error.HTTPError as exc:
                last = exc
                if exc.code not in (408, 425, 429, 500, 502, 503, 504) or attempt == self.retries:
                    raise ServiceError(502, f"upstream HTTP {exc.code}")
            except (urllib.error.URLError, TimeoutError, ConnectionError, ssl.SSLError, http.client.HTTPException) as exc:
                last = exc
                if attempt == self.retries:
                    raise ServiceError(502, f"trusted upstream unavailable: {exc}")
            time.sleep(min(self.retry_delay * (2 ** attempt), 5.0))
        raise ServiceError(502, f"trusted upstream unavailable: {last}")

    def fetch_page(self, url: str) -> tuple[bytes, str]:
        response = self._open(url, "text/html, application/vnd.pypi.simple.v1+html, */*")
        try:
            body = response.read(MAX_PAGE_BYTES + 1)
            if len(body) > MAX_PAGE_BYTES:
                raise ServiceError(502, "simple page exceeds the supported size")
            return body, response.geturl()
        finally:
            response.close()

    def fetch_file(self, url: str, expected_sha256: str, destination: pathlib.Path) -> int:
        response = self._open(url, "application/octet-stream, */*")
        digest = hashlib.sha256()
        size = 0
        try:
            with destination.open("wb") as out:
                while True:
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > self.max_artifact_bytes:
                        raise ServiceError(502, "artifact exceeds the configured maximum size")
                    digest.update(chunk)
                    out.write(chunk)
        finally:
            response.close()
        if digest.hexdigest() != expected_sha256:
            try:
                destination.unlink()
            except FileNotFoundError:
                pass
            raise ServiceError(502, "artifact sha256 does not match the trusted simple page")
        return size


class LinkRewriter(HTMLParser):
    """Rewrite only trusted PEP 503 anchors; preserve text and safe attributes."""

    def __init__(self, base_url: str, page_kind: str, allowed_hosts: set[str], cache: Cache,
                 project: str | None = None):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.page_kind = page_kind
        self.allowed_hosts = allowed_hosts
        self.cache = cache
        self.project = project
        self.pending: dict[str, dict] = {}
        self.out: list[str] = []
        self.skip_anchor = False

    def handle_starttag(self, tag, attrs):
        if tag.lower() != "a":
            return
        self.skip_anchor = False
        href = None
        safe = []
        for key, value in attrs:
            if key.lower() == "href":
                href = value
            elif key.lower() in SAFE_ATTRS:
                safe.append((key, value))
        if not href:
            self.skip_anchor = True
            return
        target = urllib.parse.urljoin(self.base_url, html.unescape(href))
        if not allowed_url(target, self.allowed_hosts):
            self.skip_anchor = True
            return
        if self.page_kind == "root":
            path = urllib.parse.urlsplit(target).path.rstrip("/")
            project = normalize_project(path.rsplit("/", 1)[-1])
            if not valid_project(project):
                self.skip_anchor = True
                return
            new_href = f"/simple/{urllib.parse.quote(project)}/"
        else:
            fragment = urllib.parse.urlsplit(target).fragment
            sha256 = parse_sha256_fragment(fragment)
            clean = urllib.parse.urldefrag(target)[0]
            if not sha256 or not allowed_url(clean, self.allowed_hosts):
                self.skip_anchor = True
                return
            filename = urllib.parse.unquote(urllib.parse.urlsplit(clean).path.rsplit("/", 1)[-1])
            if not filename or "/" in filename or "\\" in filename or not filename.endswith((".whl", ".tar.gz", ".zip", ".tar.bz2", ".tgz", ".tar.xz")):
                self.skip_anchor = True
                return
            key = hashlib.sha256(clean.encode()).hexdigest()
            self.pending[key] = {"url": clean, "filename": filename, "sha256": sha256}
            new_href = f"/files/{key}/{urllib.parse.quote(filename)}#sha256={sha256}"
        parts = [f'<a href="{html.escape(new_href, quote=True)}"']
        for key, value in safe:
            if value is None:
                parts.append(f' {html.escape(key, quote=True)}')
            else:
                parts.append(f' {html.escape(key, quote=True)}="{html.escape(str(value), quote=True)}"')
        self.out.append("".join(parts) + ">")

    def handle_startendtag(self, tag, attrs):
        if tag.lower() == "a":
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag.lower() == "a":
            if self.skip_anchor:
                self.skip_anchor = False
            else:
                self.out.append("</a>")

    def handle_data(self, data):
        if not self.skip_anchor:
            self.out.append(html.escape(data))

    def flush(self) -> None:
        if self.pending:
            self.cache.register_urls(self.pending, project=self.project)
            self.pending = {}

    def close(self):
        super().close()
        self.flush()

    def document(self, title: str) -> bytes:
        prefix = f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title></head><body>\n'
        suffix = "\n</body></html>\n"
        return (prefix + "".join(self.out) + suffix).encode()


class IndexService:
    def __init__(self, upstream: Upstream, cache: Cache, page_ttl: float = 300.0):
        if page_ttl < 0:
            raise ValueError("page TTL must not be negative")
        self.upstream = upstream
        self.cache = cache
        self.page_ttl = page_ttl
        self.locks: dict[str, threading.Lock] = {}
        self.locks_guard = threading.Lock()

    def _project_lock(self, key: str) -> threading.Lock:
        with self.locks_guard:
            return self.locks.setdefault(key, threading.Lock())

    def _simple_page(self, project: str | None) -> bytes:
        key = "simple-root" if project is None else "simple:" + project
        page_kind = "root" if project is None else "project"
        with self._project_lock(key):
            cached = self.cache.get_path(key)
            entry = self.cache.entry(key) or {}
            now = time.time()
            fresh = cached is not None and (now - float(entry.get("fetched_at", 0))) < self.page_ttl
            base = entry.get("final_url") or self.upstream.root
            if fresh:
                body = cached.read_bytes()
            else:
                url = self.upstream.root if project is None else urllib.parse.urljoin(self.upstream.root, urllib.parse.quote(project) + "/")
                try:
                    body, base = self.upstream.fetch_page(url)
                except ServiceError:
                    if cached is None:
                        raise
                    # A previously verified cached page remains usable when the
                    # trusted upstream is unavailable; artifact hashes still apply.
                    body = cached.read_bytes()
                else:
                    path = pathlib.Path("pages") / ("root.html" if project is None else f"{project}.html")
                    if cached is None or cached.read_bytes() != body or entry.get("final_url") != base:
                        self.cache.put_bytes(key, body, "page", str(path))
                    with self.cache.lock:
                        if key in self.cache.index:
                            self.cache.index[key]["final_url"] = base
                            self.cache.index[key]["fetched_at"] = now
                            self.cache._write_json(self.cache.index_path, self.cache.index)
            rewriter = LinkRewriter(base, page_kind, self.upstream.allowed_hosts, self.cache, project=project)
            rewriter.feed(body.decode("utf-8", "strict"))
            rewriter.close()
            title = "Simple index" if project is None else f"Links for {project}"
            return rewriter.document(title)

    def simple_root(self) -> bytes:
        return self._simple_page(None)

    def simple_project(self, project: str) -> bytes:
        if not valid_project(project):
            raise ServiceError(404, "invalid project name")
        return self._simple_page(project)

    def artifact(self, key: str, filename: str) -> pathlib.Path:
        if not KEY_RE.fullmatch(key):
            raise ServiceError(404, "unknown artifact")
        evidence = self.cache.url_for(key)
        if not evidence or evidence.get("filename") != filename:
            raise ServiceError(404, "unknown artifact")
        if not allowed_url(evidence.get("url", ""), self.upstream.allowed_hosts):
            raise ServiceError(502, "artifact evidence is not trusted")
        with self._project_lock("file:" + key):
            cached = self.cache.get_path("file:" + key)
            if cached:
                return cached
            temp = self.cache.temp_path()
            try:
                size = self.upstream.fetch_file(evidence["url"], evidence["sha256"], temp)
                return self.cache.put_file("file:" + key, temp, size)
            finally:
                if temp.exists():
                    temp.unlink()


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "lab-python-index/1"

    def log_message(self, fmt, *args):
        # Never include Authorization or query strings in logs; only the path.
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _json(self, status: int, message: str) -> None:
        body = json.dumps({"error": message}, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _path(self) -> str:
        return urllib.parse.urlsplit(self.path).path

    def do_HEAD(self):
        self._dispatch(head=True)

    def do_GET(self):
        self._dispatch(head=False)

    def _dispatch(self, head: bool) -> None:
        service: IndexService = self.server.service
        path = self._path()
        try:
            if path == "/healthz" or path == "/healthz/":
                body = b"ok\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if not head:
                    self.wfile.write(body)
                return
            if path in ("/simple", "/simple/"):
                body = service.simple_root()
                self._send_bytes(body, "text/html; charset=utf-8", head)
                return
            if path.startswith("/simple/"):
                project = normalize_project(path[len("/simple/"):].strip("/"))
                body = service.simple_project(project)
                self._send_bytes(body, "text/html; charset=utf-8", head)
                return
            if path.startswith("/files/"):
                rest = path[len("/files/"):]
                if rest.count("/") != 1:
                    raise ServiceError(404, "unknown artifact")
                key, encoded = rest.split("/", 1)
                filename = urllib.parse.unquote(encoded)
                artifact = service.artifact(key, filename)
                self._send_file(artifact, head)
                return
            raise ServiceError(404, "not found")
        except ServiceError as exc:
            self._json(exc.status, exc.message)
        except UnicodeDecodeError:
            self._json(502, "upstream simple page is not valid UTF-8")
        except Exception:
            self._json(500, "index service failure")

    def _send_bytes(self, body: bytes, content_type: str, head: bool) -> None:
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _send_file(self, path: pathlib.Path, head: bool) -> None:
        with path.open("rb") as fh:
            size = os.fstat(fh.fileno()).st_size
            body = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "public, max-age=3600")
        self.end_headers()
        if not head:
            self.wfile.write(body)


class IndexServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, service: IndexService):
        super().__init__(address, handler)
        self.service = service


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listen", default=os.environ.get("LAB_PYPI_LISTEN", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("LAB_PYPI_PORT", "8443")))
    parser.add_argument("--tls-cert", default=os.environ.get("LAB_PYPI_TLS_CERT", ""))
    parser.add_argument("--tls-key", default=os.environ.get("LAB_PYPI_TLS_KEY", ""))
    parser.add_argument("--upstream-root", default=os.environ.get("LAB_PYPI_UPSTREAM", "https://pypi.org/simple/"))
    parser.add_argument("--allowed-host", action="append", default=[])
    parser.add_argument("--upstream-ca", default=os.environ.get("LAB_PYPI_UPSTREAM_CA", ""))
    parser.add_argument("--cache-dir", default=os.environ.get("LAB_PYPI_CACHE_DIR", "/var/cache/lab-python-index"))
    parser.add_argument("--capacity-bytes", type=int, default=int(os.environ.get("LAB_PYPI_CAPACITY_BYTES", str(20 * 1024 ** 3))))
    parser.add_argument("--max-urls", type=int, default=int(os.environ.get("LAB_PYPI_MAX_URLS", "200000")))
    parser.add_argument("--page-ttl", type=float, default=float(os.environ.get("LAB_PYPI_PAGE_TTL", "300")))
    parser.add_argument("--retries", type=int, default=int(os.environ.get("LAB_PYPI_RETRIES", "3")))
    parser.add_argument("--retry-delay", type=float, default=float(os.environ.get("LAB_PYPI_RETRY_DELAY", "0.5")))
    parser.add_argument("--timeout", type=float, default=float(os.environ.get("LAB_PYPI_TIMEOUT", "30")))
    parser.add_argument("--max-artifact-bytes", type=int, default=int(os.environ.get("LAB_PYPI_MAX_ARTIFACT_BYTES", str(2 * 1024 ** 3))))
    return parser


def parse_args(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    if not args.tls_cert or not args.tls_key:
        parser.error("TLS certificate and key are required; plaintext is not supported")
    if args.capacity_bytes <= 0 or args.max_artifact_bytes <= 0 or args.max_urls <= 0 or args.page_ttl < 0 or args.retries < 0 or args.retry_delay < 0:
        parser.error("invalid capacity/page/retry limits")
    return args


def make_service(args) -> IndexService:
    allowed = {host.strip().lower() for host in args.allowed_host if host.strip()}
    if not allowed:
        configured = os.environ.get("LAB_PYPI_ALLOWED_HOSTS", "")
        allowed = {host.strip().lower() for host in configured.split(",") if host.strip()}
    if not allowed:
        allowed = {"pypi.org", "files.pythonhosted.org"}
    root = args.upstream_root
    upstream_host = urllib.parse.urlsplit(root).netloc.lower()
    allowed.add(upstream_host)
    upstream = Upstream(root, allowed, args.upstream_ca or None, args.retries, args.retry_delay,
                        args.timeout, args.max_artifact_bytes)
    cache = Cache(args.cache_dir, args.capacity_bytes, args.max_urls)
    return IndexService(upstream, cache, args.page_ttl)


def main(argv=None) -> int:
    args = parse_args(argv)
    service = make_service(args)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(args.tls_cert, args.tls_key)
    server = IndexServer((args.listen, args.port), Handler, service)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
