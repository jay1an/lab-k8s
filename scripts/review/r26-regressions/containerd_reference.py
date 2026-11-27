#!/usr/bin/env python3
"""Check the archive's pinned reference with a private, non-root containerd."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "target/review-r26"
handoff = json.loads((OUT / "image-handoff.json").read_text())
assert os.geteuid() != 0, "do not run against host root"

with tempfile.TemporaryDirectory(prefix="ctr-", dir=OUT) as directory:
    run = Path(directory)
    address = str(run / "api.sock")
    config = run / "config.toml"
    config.write_text('''version = 3
disabled_plugins = ["io.containerd.cri.v1.images", "io.containerd.cri.v1.runtime", "io.containerd.grpc.v1.cri"]
''')
    with (run / "daemon.log").open("w") as log:
        process = subprocess.Popen(["containerd", "--config", str(config), "--root", str(run / "root"),
            "--state", str(run / "state"), "--address", address], stdout=log, stderr=subprocess.STDOUT)
        command = ["ctr", "--address", address, "--namespace", "r26-reference-only"]
        try:
            for _ in range(40):
                if process.poll() is not None:
                    raise RuntimeError("private containerd failed: " + (run / "daemon.log").read_text()[-1200:])
                ready = subprocess.run(command + ["version"], capture_output=True, timeout=2)
                if ready.returncode == 0:
                    break
                time.sleep(.1)
            else:
                raise RuntimeError("private containerd did not become ready")
            imported = subprocess.run(command + ["images", "import", "--local", "--no-unpack",
                "--platform", "linux/amd64", "--digests", "--base-name", "lab.local/cpu-dev-diag",
                handoff["archive"]], capture_output=True, text=True, timeout=180)
            if imported.returncode:
                raise RuntimeError("private import failed: " + imported.stderr[-1500:])
            names = subprocess.check_output(command + ["images", "list", "--quiet"], text=True, timeout=10).splitlines()
            manifest = json.loads(subprocess.check_output(command + ["content", "get", handoff["manifest_digest"]], timeout=10))
            result = {"pinned_reference": handoff["image"], "reference_present": handoff["image"] in names,
                      "manifest_content_present": manifest["schemaVersion"] == 2,
                      "private_daemon": True, "host_daemon_used": False, "unpacked": False,
                      "application_started": False, "uid": os.getuid()}
            (OUT / "containerd-reference.json").write_text(json.dumps(result, indent=2) + "\n")
            print(json.dumps(result), flush=True)
            if not result["reference_present"]:
                raise RuntimeError("the pinned reference is absent")
        finally:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=8)
