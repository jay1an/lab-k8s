"""Run the Coder CPU-to-GPU acceptance after opening the pilot TLS tunnel."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import secrets
import shlex
import ssl
import subprocess
import tarfile
import time
from urllib.request import Request, urlopen

CONTROL = "lab-coder-pilot"
WORKSPACES = "lab-coder-pilot-ws"


class Pilot:
    def __init__(self, args):
        self.args = args
        self.ca = args.bundle / "ca.pem"
        self.token = (args.bundle / "session").read_text().strip()
        self.context = ssl.create_default_context(cafile=self.ca)
        with urlopen(
            Request("https://127.0.0.1:18443/api/v2/users/me", headers={"Coder-Session-Token": self.token}),
            context=self.context,
            timeout=15,
        ) as response:
            self.owner = json.load(response)["id"]

    def kubectl(self, *args, data=None, timeout=900, capture=False):
        command = shlex.join(("kubectl", *args))
        return subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", self.args.ssh_host, command],
            input=data, stdin=subprocess.DEVNULL if data is None else None,
            timeout=timeout, check=True, stdout=subprocess.PIPE if capture else None,
        ).stdout

    def configure_cli(self):
        for name, data in (("ca.pem", self.ca.read_bytes()), ("session", self.token.encode() + b"\n")):
            self.kubectl(
                "-n", CONTROL, "exec", "-i", "deploy/coder", "--", "sh", "-ec",
                'umask 077; mkdir -p /tmp/coder-pilot-cli; cat >"/tmp/coder-pilot-cli/$1"', "sh", name,
                data=data,
            )

    def cli(self, *args, data=None, capture=False):
        return self.kubectl(
            "-n", CONTROL, "exec", "-i", "deploy/coder", "--", "sh", "-ec",
            'export CODER_SESSION_TOKEN="$(cat /tmp/coder-pilot-cli/session)" '
            'CODER_CLIENT_TLS_CA_FILE=/tmp/coder-pilot-cli/ca.pem; '
            'exec "$LAB_CODER_EXECUTABLE" --url https://127.0.0.1:18443 "$@"',
            "sh", *args, data=data, capture=capture,
        )

    def push(self, name, gpu_model=None, *, home_claim="home"):
        values = {
            "compute_node": self.args.worker,
            "workspace_image": self.args.image,
            "personal_homes": json.dumps({self.owner: {"claim": home_claim, "uid": self.args.uid}}),
        }
        if gpu_model:
            values["gpu_model"] = gpu_model
            values["available_gpu_model"] = gpu_model
            values["available_gpu_count"] = "1"
        options = [option for key, value in values.items() for option in ("--variable", f"{key}={value}")]
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            template = Path(__file__).with_name("workspace")
            for file in ("main.tf", ".terraform.lock.hcl"):
                if (template / file).exists():
                    archive.add(template / file, arcname=file)
        self.cli("templates", "push", name, "--directory", "-", "--yes", *options, data=buffer.getvalue())

    def ssh(self, name, command):
        result = self.cli("ssh", "--disable-autostart", name, "--", shlex.join(command), capture=True)
        return result.decode().strip()

    def create(self, name):
        self.cli("create", name, "--template", name, "--yes", "--parameter", "cpu=500m", "--parameter", "memory=1Gi")

    def stop(self, name):
        self.cli("stop", name, "--yes")
        deadline = time.monotonic() + 75
        while time.monotonic() < deadline:
            raw = self.kubectl("-n", WORKSPACES, "get", "pods", "-l", "app=coder-workspace", "-o", "json", capture=True)
            if not json.loads(raw)["items"]:
                return
            time.sleep(2)
        raise RuntimeError(f"{name} stopped in Coder but its Pod remains")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--ssh-host", required=True)
    parser.add_argument("--worker", required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--uid", required=True, type=int)
    parser.add_argument("--gpu-model", required=True)
    args = parser.parse_args()
    subprocess.run(
        ["python3", str(Path(__file__).with_name("bootstrap.py")), str(args.bundle)],
        check=True,
    )
    pilot = Pilot(args)
    pilot.configure_cli()
    nonce = secrets.token_hex(4)
    cpu, gpu = (f"pilot-{mode}-{nonce}" for mode in ("cpu", "gpu"))
    marker = "/home/dev/.coder-pilot-" + nonce
    receipt = {}
    pilot.push(cpu)
    pilot.create(cpu)
    try:
        receipt["cpu"] = pilot.ssh(cpu, [
            "sh", "-ec", 'printf "%s" "$1" >"$2"; id -u; cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/memory.max',
            "sh", nonce, marker,
        ]).splitlines()
        assert receipt["cpu"] == [str(args.uid), "50000 100000", "1073741824"], receipt["cpu"]
    finally:
        pilot.stop(cpu)
    pilot.push(gpu, args.gpu_model)
    pilot.create(gpu)
    try:
        receipt["gpu"] = pilot.ssh(gpu, [
            "sh", "-ec", 'sha256sum "$1"; nvidia-smi --query-gpu=name --format=csv,noheader; rm -- "$1"',
            "sh", marker,
        ]).splitlines()
        assert receipt["gpu"][0].split()[0] == hashlib.sha256(nonce.encode()).hexdigest()
        assert receipt["gpu"][1:] == [args.gpu_model.replace("-", " ")]
    finally:
        pilot.stop(gpu)
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
