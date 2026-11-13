#!/usr/bin/env python3
"""Static checks on the rendered official Coder candidate.

Verifies the pinned digest, the absence of a mutable tag, the candidate
namespace, the external database wiring, the service shape and the security
context. This is a render-time check, not cluster acceptance.
"""
import json
from pathlib import Path
import sys

import yaml

PROBLEMS = []


def fail(message):
    PROBLEMS.append(message)


def documents(path):
    return [document for document in yaml.safe_load_all(Path(path).read_text()) if document]


def main():
    if len(sys.argv) != 3:
        print("usage: check_render.py rendered.yaml chart.lock.json", file=sys.stderr)
        return 2
    rendered, lock = sys.argv[1], json.loads(Path(sys.argv[2]).read_text())
    image = lock["image"]
    pinned = "%s@%s" % (image["repository"], image["amd64Digest"])
    mutable = "%s:%s" % (image["repository"], image["tag"])
    docs = documents(rendered)
    by_kind = {}
    for document in docs:
        by_kind.setdefault(document.get("kind"), []).append(document)

    deployments = by_kind.get("Deployment", [])
    if len(deployments) != 1 or deployments[0]["metadata"]["name"] != "coder":
        fail("expected exactly one coder Deployment")
    else:
        deployment = deployments[0]
        pod = deployment["spec"]["template"]["spec"]
        containers = [item for item in pod["containers"] if item["name"] == "coder"]
        if not containers:
            fail("coder container missing")
        else:
            container = containers[0]
            if container.get("image") != pinned:
                fail("coder image is not pinned to %s" % pinned)
            security = container.get("securityContext", {})
            if security.get("runAsNonRoot") is not True:
                fail("coder container must runAsNonRoot")
            if security.get("readOnlyRootFilesystem") is not True:
                fail("coder container must have a read-only root filesystem")
            env = {item["name"]: item for item in container.get("env", []) if "name" in item}
            access = env.get("CODER_ACCESS_URL", {}).get("value")
            if access != "https://coder.lab.internal":
                fail("CODER_ACCESS_URL must be the candidate entry, found %r" % access)
            database = env.get("CODER_PG_CONNECTION_URL", {}).get("valueFrom", {}).get("secretKeyRef", {})
            if database.get("name") != "coder-postgres" or database.get("key") != "url":
                fail("CODER_PG_CONNECTION_URL must come from Secret coder-postgres key url")
        if deployment["spec"].get("replicas") != 1:
            fail("candidate must run exactly one coderd replica")
        if pod.get("nodeSelector", {}).get("kubernetes.io/hostname") != "lab-control-01":
            fail("candidate must be pinned to the control node")
    if mutable in Path(rendered).read_text():
        fail("rendered output still contains the mutable tag " + mutable)

    services = by_kind.get("Service", [])
    if not services or services[0]["spec"].get("type") != "ClusterIP":
        fail("coder Service must be ClusterIP behind the gateway")
    if any(item["spec"].get("type") == "LoadBalancer" for item in services):
        fail("LoadBalancer service is not allowed in the pilot")
    if "Ingress" in by_kind:
        fail("ingress must stay disabled; the gateway owns routing")
    if "StatefulSet" in by_kind:
        fail("candidate must not deploy its own database")

    report = {"version": 1, "documents": len(docs), "kinds": sorted(by_kind),
              "image": pinned, "problems": PROBLEMS, "ok": not PROBLEMS}
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if not PROBLEMS else 1


if __name__ == "__main__":
    sys.exit(main())
