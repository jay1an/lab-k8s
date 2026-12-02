#!/usr/bin/env python3
"""Resolve the delivered GPU OCI reference in a private unprivileged containerd."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]


def main():
    if os.geteuid() == 0:
        raise SystemExit("Use the normal build user; this review never uses the host daemon.")
    os.umask(0o077)
    candidate = json.loads((ROOT / "deploy/candidate-artifacts/r33-gpu-pilot/candidate-image.json").read_text())
    archive = Path(candidate["archive"])
    image = candidate["image"]
    base_name, digest = image.split("@", 1)
    out = ROOT / "target/review-r33k-reference"
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    report_path = out / "containerd-reference.json"
    report_path.unlink(missing_ok=True)
    if shutil.disk_usage(out).free < archive.stat().st_size + (1 << 30):
        raise RuntimeError("not enough space for an isolated compressed content store")
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="ctr-", dir=out) as directory:
        run = Path(directory)
        address = str(run / "api.sock")
        config = run / "config.toml"
        config.write_text('version = 3\ndisabled_plugins = ["io.containerd.cri.v1.images", "io.containerd.cri.v1.runtime", "io.containerd.grpc.v1.cri"]\n')
        with (run / "daemon.log").open("w") as log:
            process = subprocess.Popen(["containerd", "--config", str(config), "--root", str(run / "root"),
                                        "--state", str(run / "state"), "--address", address],
                                       stdout=log, stderr=subprocess.STDOUT)
            command = ["ctr", "--address", address, "--namespace", "r33k-reference-only"]
            try:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError("private containerd exited: " + (run / "daemon.log").read_text()[-1000:])
                    ready = subprocess.run(command + ["version"], capture_output=True, timeout=2)
                    if ready.returncode == 0:
                        break
                    time.sleep(.1)
                else:
                    raise RuntimeError("private containerd readiness timeout")
                imported = subprocess.run(command + ["images", "import", "--local", "--no-unpack", "--platform", "linux/amd64",
                                                     "--digests", "--base-name", base_name, str(archive)],
                                          capture_output=True, text=True, timeout=240)
                if imported.returncode:
                    raise RuntimeError("private OCI import failed: " + imported.stderr[-1500:])
                names = subprocess.check_output(command + ["images", "list", "--quiet"], text=True, timeout=10).splitlines()
                manifest = json.loads(subprocess.check_output(command + ["content", "get", digest], timeout=10))
                report = {"pinned_reference": image, "reference_present": image in names,
                          "config_matches": manifest["config"]["digest"] == candidate["config_id"],
                          "manifest_present": manifest["schemaVersion"] == 2, "private_daemon": True,
                          "host_daemon_used": False, "unpacked": False, "node_images_imported": False,
                          "elapsed_seconds": round(time.monotonic() - started, 2)}
                report_path.write_text(json.dumps(report, indent=2) + "\n")
                print(json.dumps(report), flush=True)
                if not all(report[k] for k in ("reference_present", "config_matches", "manifest_present")):
                    raise RuntimeError("delivered pinned reference is not resolvable")
            finally:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=8)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
