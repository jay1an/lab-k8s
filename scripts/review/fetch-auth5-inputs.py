#!/usr/bin/env python3
"""Fetch public review inputs in bounded, resumable ranges; never installs them.

Keycloak digest comes from its GitHub release API; its Maven Central copy is
checked against that same digest. JDK digest comes from Microsoft's release
checksum file. Slow GitHub asset downloads are avoided.
The process changes only its own ignored cache. It does not use system Java,
containers, secrets, credentials or the existing identity service.
"""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2] / "target/review-round6-joint/auth5-inputs"
ASSETS = [
    dict(name="keycloak-26.8.2.zip", size=173780410,
         sha256="321ffee62ec28fab18fe885d8cd62cc814edce72a35cd062dc81b504c1a406b3",
         checksum_source="https://api.github.com/repos/keycloak/keycloak/releases/tags/26.8.2",
         url="https://repo.maven.apache.org/maven2/org/keycloak/keycloak-quarkus-dist/26.8.2/keycloak-quarkus-dist-26.8.2.zip"),
    dict(name="microsoft-jdk-25.0.5.0.2-linux-x64.tar.gz", size=224665354,
         sha256="173e8e4286289335b422b591c88a1f553fc44c701a876a7c8dd29037a598fc14",
         checksum_source="https://aka.ms/download-jdk/microsoft-jdk-25.0.5.0.2-linux-x64.tar.gz.sha256sum.txt",
         url="https://aka.ms/download-jdk/microsoft-jdk-25.0.5.0.2-linux-x64.tar.gz"),
]
CHUNK = 1024 * 1024
CANCEL = threading.Event()


def sha(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(asset, start):
    stop = min(start + CHUNK, asset["size"]) - 1
    target = ROOT / (asset["name"] + ".parts") / str(start)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size == stop - start + 1:
        return
    expected = f"bytes {start}-{stop}/{asset['size']}"
    error = None
    for attempt in range(3):
        if CANCEL.is_set():
            return
        temp = target.with_suffix(".partial")
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(asset["url"], headers={"Range": f"bytes={start}-{stop}", "User-Agent": "lab-candidate-review"})
            begun = time.monotonic()
            with opener.open(req, timeout=10) as response, temp.open("wb") as stream:
                if response.status != 206 or response.headers.get("Content-Range") != expected:
                    raise RuntimeError("server did not honor the requested range")
                remaining = stop - start + 1
                while remaining:
                    if CANCEL.is_set():
                        raise InterruptedError("download stopped")
                    body = response.read(min(65536, remaining))
                    if not body:
                        raise RuntimeError("incomplete range")
                    stream.write(body)
                    remaining -= len(body)
                    if time.monotonic() - begun > 45:
                        raise TimeoutError("range exceeded time budget")
            temp.replace(target)
            return
        except Exception as exc:
            error = type(exc).__name__
            temp.unlink(missing_ok=True)
    raise RuntimeError(f"{asset['name']} range {start} failed: {error}")


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    pending = [a for a in ASSETS if not (ROOT / a["name"]).exists() or sha(ROOT / a["name"]) != a["sha256"]]
    jobs = [(a, start) for a in pending for start in range(0, a["size"], CHUNK)]
    print(json.dumps({"ranges": len(jobs), "workers": 12, "cache": str(ROOT)}), flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        futures = [pool.submit(fetch, a, start) for a, start in jobs]
        try:
            for count, future in enumerate(concurrent.futures.as_completed(futures), 1):
                future.result()
                if count % 12 == 0 or count == len(jobs):
                    print(json.dumps({"completed_ranges": count, "total": len(jobs)}), flush=True)
        except BaseException:
            CANCEL.set()
            for future in futures:
                future.cancel()
            raise
    for asset in pending:
        target = ROOT / asset["name"]
        if target.exists():
            raise RuntimeError("an existing nonmatching asset will not be overwritten")
        temp = target.with_suffix(target.suffix + ".assembling")
        with temp.open("wb") as stream:
            for start in range(0, asset["size"], CHUNK):
                stream.write((ROOT / (asset["name"] + ".parts") / str(start)).read_bytes())
        if temp.stat().st_size != asset["size"] or sha(temp) != asset["sha256"]:
            raise RuntimeError("assembled archive does not match upstream SHA-256")
        temp.replace(target)
        print(json.dumps({"verified": asset["name"], "sha256": asset["sha256"]}), flush=True)
    (ROOT / "verified.json").write_text(json.dumps(ASSETS, indent=2) + "\n")


if __name__ == "__main__":
    main()
