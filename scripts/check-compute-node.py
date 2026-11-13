#!/usr/bin/env python3
"""Report read-only Kubernetes prerequisites for explicitly selected compute nodes."""

import argparse
import json
import re
import subprocess
import sys


CONTROL_ROLES = {"node-role.kubernetes.io/control-plane", "node-role.kubernetes.io/master"}
NFS_DRIVER = "nfs.csi.k8s.io"


def get(context, *resources, namespace=None, optional=False):
    args = ["kubectl", "--context", context, "--request-timeout=15s"]
    if namespace:
        args.extend(["--namespace", namespace])
    args.extend(["get", *resources, "-o", "json"])
    if optional:
        args.append("--ignore-not-found")
    response = subprocess.run(args, check=True, capture_output=True, text=True, timeout=20)
    return json.loads(response.stdout) if response.stdout.strip() else {}


def conditions(obj):
    return {item["type"]: item["status"] for item in obj.get("status", {}).get("conditions", [])}


def calico_ready_nodes(daemonset, pods):
    uid = daemonset.get("metadata", {}).get("uid")
    if not uid:
        return set()
    return {
        pod["spec"]["nodeName"]
        for pod in pods
        if pod["spec"].get("nodeName")
        and not pod["metadata"].get("deletionTimestamp")
        and any(ref.get("controller") and ref.get("kind") == "DaemonSet" and ref.get("uid") == uid
                for ref in pod["metadata"].get("ownerReferences", []))
        and pod["status"].get("phase") == "Running"
        and conditions(pod).get("Ready") == "True"
    }


def node_summary(node, controls):
    name = node["metadata"]["name"]
    labels = node["metadata"].get("labels", {})
    return {
        "name": name,
        "controlPlane": name in controls or bool(CONTROL_ROLES.intersection(labels)),
        "ready": conditions(node).get("Ready", "Unknown"),
        "cordoned": node.get("spec", {}).get("unschedulable", False),
    }


def check_node(node, summary, selector, image, calico_ready, csi_registered):
    name = summary["name"]
    labels = node["metadata"].get("labels", {})
    status = node.get("status", {})
    info = status.get("nodeInfo", {})
    health = conditions(node)
    taints = [
        {"key": taint["key"], "effect": taint["effect"]}
        for taint in node.get("spec", {}).get("taints", [])
        if taint["effect"] in ("NoSchedule", "NoExecute")
    ]
    os_arch_ok = (
        (info.get("operatingSystem"), info.get("architecture")) == ("linux", "amd64")
        and labels.get("kubernetes.io/os") == "linux"
        and labels.get("kubernetes.io/arch") == "amd64"
    )
    pressure = {
        key: health.get(key, "Unknown") for key in ("MemoryPressure", "DiskPressure", "PIDPressure")
    }
    cache = "not-requested"
    if image:
        names = {ref for item in status.get("images", []) for ref in item.get("names", [])}
        cache = "reported" if image in names else "not-reported"
    problems = [
        message for ok, message in (
            (not summary["controlPlane"], "Node is a control-plane node"),
            (summary["ready"] == "True", "Node Ready is not True"),
            (not summary["cordoned"], "Node is cordoned"),
            (os_arch_ok, "Node info and scheduling labels must agree on linux/amd64"),
            (labels.get(selector[0]) == selector[1], "Compute selector does not match"),
            (not taints, "Node has scheduling taints the workspace does not tolerate"),
            (all(value == "False" for value in pressure.values()), "Node pressure is present or unknown"),
            (health.get("NetworkUnavailable") not in ("True", "Unknown"), "Node network is unavailable or unknown"),
            (name in calico_ready, "Calico has no Ready DaemonSet Pod on this node"),
            (name in csi_registered, "NFS CSI driver is not registered on this node"),
        ) if not ok
    ]
    return {
        **summary,
        "os": info.get("operatingSystem"),
        "architecture": info.get("architecture"),
        "computeLabel": labels.get(selector[0]),
        "schedulingTaints": taints,
        "pressure": pressure,
        "networkUnavailable": health.get("NetworkUnavailable", "NotReported"),
        "calicoReady": name in calico_ready,
        "nfsCsiRegistered": name in csi_registered,
        "workspaceImageCache": cache,
        "problems": problems,
    }


def report(args):
    nodes = get(args.context, "nodes")["items"]
    controls = set(args.control_node)
    by_name = {node["metadata"]["name"]: node for node in nodes}
    summaries = {name: node_summary(node, controls) for name, node in by_name.items()}
    driver = get(args.context, "csidriver", NFS_DRIVER, optional=True)
    policy = driver.get("spec", {}).get("fsGroupPolicy")
    daemonset = get(args.context, "daemonset", args.calico_daemonset,
                    namespace=args.calico_namespace, optional=True)
    selected = sorted(set(args.node))
    calico_ready = set()
    registered = set()
    if selected and daemonset:
        pods = get(args.context, "pods", namespace=args.calico_namespace)["items"]
        calico_ready = calico_ready_nodes(daemonset, pods)
    if selected and driver:
        registered = {
            node["metadata"]["name"]
            for node in get(args.context, "csinodes")["items"]
            if any(item["name"] == NFS_DRIVER for item in (node["spec"].get("drivers") or []))
        }
    checks = [
        check_node(by_name[name], summaries[name], args.compute_label, args.workspace_image, calico_ready, registered)
        if name in by_name else {"name": name, "problems": ["Node does not exist in this context"]}
        for name in selected
    ]
    problems = []
    if not selected:
        problems.append("Select a confirmed compute node with --node")
    if not daemonset:
        problems.append("Calico DaemonSet is missing")
    if policy != "None":
        problems.append("NFS CSI must be installed with fsGroupPolicy=None")
    return {
        "context": args.context,
        "computeSelector": "=".join(args.compute_label),
        "workspaceImage": args.workspace_image,
        "inventory": [summaries[name] for name in sorted(summaries)],
        "calicoDaemonSetFound": bool(daemonset),
        "nfsCsiFsGroupPolicy": policy,
        "nodes": checks,
        "problems": problems,
        "kubernetesPrerequisitesPassed": not problems and not any(node["problems"] for node in checks),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", required=True)
    parser.add_argument("--control-node", action="append", required=True, help="Explicit control node to exclude, repeatable")
    parser.add_argument("--node", action="append", default=[], help="Confirmed compute node to check, repeatable")
    parser.add_argument("--compute-label", default="resources.lab.internal/role=compute")
    parser.add_argument("--workspace-image", help="Exact repository@sha256 digest to look for in Node status")
    parser.add_argument("--calico-namespace", default="calico-system")
    parser.add_argument("--calico-daemonset", default="calico-node")
    args = parser.parse_args()
    args.compute_label = args.compute_label.split("=", 1)
    if len(args.compute_label) != 2 or not all(args.compute_label):
        parser.error("--compute-label requires a nonempty key=value")
    if args.workspace_image and not re.fullmatch(r"[^@\s]+@sha256:[0-9a-f]{64}", args.workspace_image):
        parser.error("--workspace-image must be an exact repository@sha256 reference")
    if args.calico_daemonset.startswith("-"):
        parser.error("--calico-daemonset must be a resource name")
    try:
        result = report(args)
    except subprocess.CalledProcessError as exc:
        print(exc.stderr.strip() or str(exc), file=sys.stderr)
        return 1
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result["kubernetesPrerequisitesPassed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
