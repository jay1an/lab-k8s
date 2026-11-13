#!/usr/bin/env python3
"""Read-only verification of locked official OCI objects and APT metadata hashes."""
import hashlib
import json
from pathlib import Path
import urllib.request


def get(url, headers=None):
    request = urllib.request.Request(url, headers={"User-Agent": "lab-resource-portal-source-verification/1", **(headers or {})})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def checked(body, digest):
    actual = "sha256:" + hashlib.sha256(body).hexdigest()
    if actual != digest:
        raise RuntimeError("locked source digest mismatch")


def main():
    lock = json.loads((Path(__file__).resolve().parent / "sources.lock.json").read_text())
    base = lock["base"]
    token = json.loads(get("https://auth.docker.io/token?service=registry.docker.io&scope=repository:" + base["repository"] + ":pull"))["token"]
    headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json"}
    registry = "https://registry-1.docker.io/v2/" + base["repository"]
    body = get(registry + "/manifests/" + base["discoveryIndexDigest"], headers)
    checked(body, base["discoveryIndexDigest"])
    if not any(item["digest"] == base["manifestDigest"] and item.get("platform", {}).get("os") == "linux"
               and item.get("platform", {}).get("architecture") == "amd64" for item in json.loads(body)["manifests"]):
        raise RuntimeError("locked index does not reference the amd64 manifest")
    body = get(registry + "/manifests/" + base["manifestDigest"], headers)
    checked(body, base["manifestDigest"])
    manifest = json.loads(body)
    if manifest["config"]["digest"] != base["configDigest"]:
        raise RuntimeError("locked manifest/config reference mismatch")
    body = get(registry + "/blobs/" + base["configDigest"], headers)
    checked(body, base["configDigest"])
    config = json.loads(body)
    if (config["os"], config["architecture"]) != (base["os"], base["architecture"]):
        raise RuntimeError("locked base is not the expected target platform")
    for source in lock["apt"]:
        checked(get(source["url"]), "sha256:" + source["sha256"])
    print("Locked official OCI manifest/config verified as linux/amd64; APT InRelease hashes match. This is not a workspace image build or package-signature check.")


if __name__ == "__main__":
    main()
