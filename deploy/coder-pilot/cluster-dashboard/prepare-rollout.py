"""Render checked forward and rollback patches for the cached Coder pilot."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re


def render(deployment, sha, compute_label, gpu_model_label, browser_host=None):
    if (deployment["kind"] != "Deployment"
        or deployment["metadata"]["namespace"] != "lab-coder-pilot"
        or deployment["metadata"]["name"] != "coder"):
        raise ValueError("expected the lab-coder-pilot Coder Deployment")
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("expected the SHA-256 of the checked Linux executable")
    spec = deployment["spec"]
    if spec["strategy"] != {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0}}:
        raise ValueError("the pilot requires a rolling update that preserves the ready Pod")
    old = spec["template"]
    new = deepcopy(old)
    container = new["spec"]["containers"][0]
    if (container["name"] != "coder" or container["imagePullPolicy"] != "Never"
        or not any(item["name"] == "LAB_CODER_EXECUTABLE" for item in container["env"])):
        raise ValueError("expected the cached pilot")
    dashboard_env = [
        {"name": "LAB_CLUSTER_DASHBOARD", "value": "1"},
        {"name": "LAB_CLUSTER_GPU_MODEL_LABEL", "value": gpu_model_label},
        {"name": "LAB_CLUSTER_COMPUTE_LABEL", "value": compute_label},
        {"name": "CODER_OAUTH2_GITHUB_DEFAULT_PROVIDER_ENABLE", "value": "false"},
        {"name": "CODER_SECURE_AUTH_COOKIE", "value": "true"},
    ]
    if browser_host:
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", browser_host):
            raise ValueError("expected the internal Coder hostname")
        dashboard_env += [
            {"name": "CODER_WILDCARD_ACCESS_URL", "value": f"*.apps.{browser_host}"},
            {"name": "LAB_CODER_BROWSER_URL", "value": f"https://{browser_host}"},
        ]
    command = container["command"][-1]
    server = 'exec "$LAB_CODER_EXECUTABLE" server'
    flag = " --external-auth-github-default-provider-enable=false"
    if command.count(server) != 1:
        raise ValueError("expected the managed Coder start command")
    if server + flag not in command:
        container["command"][-1] = command.replace(server, server + flag, 1)
    dashboard_keys = {item["name"] for item in dashboard_env}
    container["env"] = [item for item in container["env"] if item["name"] not in dashboard_keys] + dashboard_env
    annotations = new["metadata"].setdefault("annotations", {})
    annotations["lab.example/coder-release"] = "v2.38.7+lab.local.password"
    annotations["lab.example/coder-binary-sha256"] = sha
    new["metadata"]["labels"]["lab.example/coder-release"] = f"v2-38-7-cluster-{sha[:12]}"
    return {
        name: [
            {"op": "test", "path": "/spec/template", "value": expected},
            {"op": "replace", "path": "/spec/template", "value": replacement},
        ]
        for name, expected, replacement in (
            ("deploy-patch.json", old, new), ("rollback-patch.json", new, old))
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deployment", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--binary-sha256", required=True)
    parser.add_argument("--compute-label", required=True)
    parser.add_argument("--gpu-model-label", required=True)
    parser.add_argument("--browser-host")
    args = parser.parse_args()
    patches = render(json.loads(args.deployment.read_text()), args.binary_sha256,
                     args.compute_label, args.gpu_model_label, args.browser_host)
    args.output.mkdir(mode=0o700)
    for name, value in patches.items():
        (args.output / name).write_text(json.dumps(value, indent=2) + "\n")


if __name__ == "__main__":
    main()
