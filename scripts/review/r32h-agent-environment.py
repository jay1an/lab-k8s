#!/usr/bin/env python3
"""Review the actual pre-Agent PATH + startup + nonlogin metadata inheritance."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = ROOT / "deploy/coder-pilot/workspace"
TERRAFORM = "/home/jay1an/coder/toolchain/bin/terraform"


def main():
    source = (WORKSPACE / "main.tf").read_text()
    checks = []
    with tempfile.TemporaryDirectory(prefix="r32h-agent-environment-") as directory:
        root = Path(directory)
        config = root / "terraform"
        config.mkdir()
        (config / "scripts").symlink_to(WORKSPACE / "scripts", target_is_directory=True)
        expression = source.split('resource "coder_script" "workspace_startup" {', 1)[1].split("script       = ", 1)[1].split("\n}", 1)[0]
        (config / "main.tf").write_text("locals {\n startup = " + expression + "\n}\n")
        result = subprocess.run([TERRAFORM, "console", "-no-color"], cwd=config,
                                input="jsonencode(local.startup)\n", text=True, capture_output=True,
                                check=True, timeout=15)
        startup = json.loads(json.loads(result.stdout))
        bindir, home = root / "bin", root / "home"
        home.mkdir()
        install = root / "install.sh"
        install.write_text(startup.replace("/tmp/coder-bin", str(bindir)))

        # This is the real template tail, not a replacement PATH invented by QA.
        pod_command = source.split('command = ["/usr/bin/tini", "-g", "--", "/bin/sh", "-ec", <<-SCRIPT', 1)[1].split("\n          SCRIPT", 1)[0]
        before_agent = pod_command.split("${coder_agent.workspace.init_script}", 1)[0]
        tail = before_agent[before_agent.index('            LAB_HOME="$HOME"; export LAB_HOME'):]
        tail = tail.replace('${file("${path.module}/scripts/ensure-dev.sh")}', (WORKSPACE / "scripts/ensure-dev.sh").read_text())
        tail = tail.replace("/tmp/coder-bin", str(bindir))
        metadata_section = source.split('key          = "workspace_runtime_v1"', 1)[1]
        metadata_command = json.loads(re.search(r"script\s*=\s*(\"[^\"]*\")", metadata_section).group(1))

        # The Agent substitute retains its parent's environment exactly as an
        # ordinary child does. No official Coder/real workspace is started here.
        agent_stub = '/bin/sh "$INSTALL_SCRIPT"\n/bin/sh -c \'command -v workspace-status\'\n/bin/sh -c ' + "'" + metadata_command + "'\n"
        environment = {**os.environ, "HOME": str(home), "INSTALL_SCRIPT": str(install),
                       "PATH": "/usr/local/bin:/usr/bin:/bin", "EXPECTED_GPUS": "0",
                       "NVIDIA_SMI": "/missing-r32h-gpu-tool"}
        result = subprocess.run(["/bin/sh", "-ec", tail + agent_stub], env=environment,
                                text=True, capture_output=True, timeout=15)
        lines = result.stdout.splitlines()
        document = json.loads(lines[-1]) if result.returncode == 0 and lines else {}
        checks.append({"name": "template-exports-tool-PATH-before-Agent", "passed": 'export PATH="/tmp/coder-bin:$PATH"' in before_agent})
        checks.append({"name": "nonlogin-discovers-installed-command-after-bootstrap", "passed": result.returncode == 0 and str(bindir / "workspace-status") in lines})
        checks.append({"name": "exact-metadata-command-produces-JSON-with-inherited-environment", "passed": document.get("schema_version") == 1 and "processes" not in document and "\x1b" not in result.stdout})

        # Keep W5's cleared-environment result as a distinct negative control.
        negative = subprocess.run(["/bin/sh", "-c", "command -v workspace-status"], env=environment,
                                  text=True, capture_output=True, timeout=5)
        checks.append({"name": "negative-control-with-bootstrap-omitted-fails-discovery", "passed": negative.returncode != 0})
        report = {"synthetic": True, "official_agent_started": False,
                  "metadata_command": metadata_command, "checks": checks,
                  "passed": sum(item["passed"] for item in checks),
                  "failed": sum(not item["passed"] for item in checks),
                  "real_user_files_changed": False}
    output = ROOT / "target/review-r32h-agent-environment/review.json"
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    print(json.dumps(report))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
