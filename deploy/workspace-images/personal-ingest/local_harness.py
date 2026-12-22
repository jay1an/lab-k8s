#!/usr/bin/env python3
"""Start an isolated loopback artifact service for W1/W2 local integration.

This creates only temporary files under a local directory and runs the same
service.py used by the tests. It never contacts production, a real registry,
Docker, or NAS. Tokens are written to mode-0600 files; the connection JSON
contains paths, not token values, and the caller can delete the directory.
"""
from __future__ import annotations
import argparse
import json
import pathlib
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--directory", default="")
    ap.add_argument("--connection-file", default="")
    ap.add_argument("--tls-cert", default="")
    ap.add_argument("--tls-key", default="")
    ap.add_argument("--registry-allowlist", default="")
    ap.add_argument("--registry-ca-file", default="")
    ap.add_argument("--allow-loopback-registry", action="store_true")
    args = ap.parse_args(argv)
    if bool(args.tls_cert) != bool(args.tls_key):
        ap.error("TLS certificate and key must be supplied together")
    directory = pathlib.Path(args.directory or tempfile.mkdtemp(prefix="r57-personal-ingest-"))
    directory.mkdir(parents=True, exist_ok=True)
    write = directory / "write.token"
    read = directory / "read.token"
    write.write_text("r57-local-write-" + secrets.token_hex(16))
    read.write_text("r57-local-read-" + secrets.token_hex(16))
    write.chmod(0o600)
    read.chmod(0o600)
    port = args.port or free_port()
    command = [
        sys.executable, str(ROOT / "service.py"), "--listen", "127.0.0.1", "--port", str(port),
        "--storage-dir", str(directory / "storage"), "--write-token-file", str(write),
        "--read-token-file", str(read), "--workers", "2",
        "--registry-allowlist", args.registry_allowlist,
    ]
    if args.registry_ca_file:
        command += ["--registry-ca-file", args.registry_ca_file]
    if args.allow_loopback_registry:
        command += ["--allow-loopback-registry"]
    if args.tls_cert:
        command += ["--tls-cert", args.tls_cert, "--tls-key", args.tls_key]
    process = subprocess.Popen(command, stdout=sys.stderr, stderr=sys.stderr)
    connection = {
        "base_url": ("https" if args.tls_cert else "http") + f"://127.0.0.1:{port}",
        "write_token_file": str(write),
        "read_token_file": str(read),
        "storage_dir": str(directory / "storage"),
        "pid": process.pid,
    }
    if args.connection_file:
        pathlib.Path(args.connection_file).write_text(json.dumps(connection, indent=2) + "\n")
    print(json.dumps(connection), flush=True)
    stop = False
    def terminate(_signum, _frame):
        nonlocal stop
        stop = True
    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGINT, terminate)
    try:
        deadline = time.time() + 10
        while time.time() < deadline:
            if process.poll() is not None:
                return process.returncode or 1
            time.sleep(0.05)
            if stop:
                break
        while not stop and process.poll() is None:
            time.sleep(0.1)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
