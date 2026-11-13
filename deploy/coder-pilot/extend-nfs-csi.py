"""Render a second, single-node NFS CSI DaemonSet from the installed pilot."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re


def render(source, node, name):
    if (
        source.get("kind") != "DaemonSet"
        or source["metadata"]["name"] != "csi-nfs-node"
        or not re.fullmatch(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?", node)
        or not re.fullmatch(r"csi-nfs-node-[a-z0-9]([-a-z0-9]*[a-z0-9])?", name)
        or len(name) > 63
    ):
        raise ValueError("expected the installed NFS CSI pilot, worker hostname and new DaemonSet name")
    spec = deepcopy(source["spec"])
    pod = spec["template"]["spec"]
    selector = pod["nodeSelector"]
    if selector["lab.example/role"] != "compute" or selector["kubernetes.io/hostname"] == node:
        raise ValueError("the additional worker must differ from the existing pilot node")
    for container in pod["containers"]:
        if not re.search(r"@sha256:[a-f0-9]{64}$", container["image"]):
            raise ValueError("NFS CSI images must be pinned by digest")
        container["imagePullPolicy"] = "IfNotPresent"
    selector["kubernetes.io/hostname"] = node
    spec["selector"]["matchLabels"]["app"] = name
    spec["template"]["metadata"]["labels"]["app"] = name
    return {
        "apiVersion": "apps/v1",
        "kind": "DaemonSet",
        "metadata": {"name": name, "namespace": source["metadata"]["namespace"]},
        "spec": spec,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("worker")
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    print(json.dumps(render(json.loads(args.source.read_text()), args.worker, args.name), indent=2))
