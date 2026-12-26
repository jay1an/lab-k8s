#!/usr/bin/python3 -IB
"""Disposable node endpoint for pipeline.py. No container daemon or real image execution."""

import json
import os
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).parent
MODE = os.environ["LAB_R57_CASE"]
SECOND = HERE.name == "node-b"


def state(namespace):
    if namespace not in {"lab-r57-probe", "k8s.io"}:
        raise ValueError("unexpected namespace")
    return HERE / (namespace + ".json")


def image_import(args, target):
    assert args[:-1] == ["images", "import", "--base-name", "lab.local/personal",
                         "--digests", "--platform", "linux/amd64"]
    # Derive every identifier from the actual OCI bytes. Merely echoing the
    # requested digest would not check the imported artifact.
    with tarfile.open(args[-1]) as tar:
        entry = json.load(tar.extractfile("index.json"))["manifests"][0]
        manifest = json.load(tar.extractfile("blobs/" + entry["digest"].replace(":", "/")))
    target.write_text(json.dumps({
        "ref": "lab.local/personal@" + entry["digest"],
        "manifest": entry["digest"], "media": entry["mediaType"],
        "config": manifest["config"]["digest"],
    }))


def inspect_cri(ref):
    meta = json.loads(state("k8s.io").read_text())
    assert meta["ref"] == ref
    status = {"id": meta["config"], "repoDigests": [ref]}
    if SECOND:
        if MODE == "wrong-config":
            status["id"] = "sha256:" + "0" * 64
        elif MODE == "wrong-cri":
            status["repoDigests"] = [ref + "-other"]
            status["annotations"] = {"requested": ref}
    (HERE / "inspected").touch()
    print(json.dumps({"status": status}))


def containerd(namespace, args):
    target = state(namespace)
    if args[:2] == ["images", "import"]:
        image_import(args, target)
    elif args == ["images", "list"]:
        print("REF TYPE DIGEST SIZE PLATFORMS LABELS")
        if target.exists():
            meta = json.loads(target.read_text())
            digest = meta["manifest"]
            if SECOND and MODE == "wrong-target" and namespace == "k8s.io":
                digest = "sha256:" + "0" * 64
                (HERE / "mismatch").touch()
            print(meta["ref"], meta["media"], digest, "1.0 KiB linux/amd64 -")
    elif args[0] == "run":
        assert namespace == "lab-r57-probe" and "--read-only" in args and "--privileged=false" in args
        assert json.loads(target.read_text())["ref"] in args
        checks = dict.fromkeys(("shell", "pip", "python", "venv", "coder_tini"), True)
        checks.update(gpu_driver=False, torch=False, cuda_compute=False)
        print("R57_PROBE_JSON:" + json.dumps({"jupyter": True, "checks": checks}))
    elif args[:2] == ["containers", "delete"]:
        assert namespace == "lab-r57-probe" and args[2].startswith("r57-probe-")
        (HERE / "probe-cleaned").touch()
    else:
        raise ValueError("unexpected container action")


def main():
    assert "LAB_POLICY_DATABASE_URL" not in os.environ
    assert "LAB_POLICY_PERSONAL_IMAGES_W3_TOKEN" not in os.environ
    args = sys.argv[1:]
    if args[:1] == ["--node"]:
        # Give each node a separate helper configuration and persistent
        # image inventory, while invoking the production helper itself.
        assert args == ["--node", HERE.name]
        os.environ["LAB_R57_NODE_CONFIG"] = str(HERE / "config.json")
        helper = os.environ["LAB_R57_NODE_HELPER"]
        os.execv(helper, [helper, *args])
    elif args[:3] == ["inspecti", "--output", "json"]:
        inspect_cri(args[3])
    else:
        assert args[0] == "--namespace"
        containerd(args[1], args[2:])


if __name__ == "__main__":
    main()
