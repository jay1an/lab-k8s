"""Run inside Coder's QA terminal, with the environment name supplied by the trial."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import termios
import time

root = Path("/tmp/coder-bin")
assert shutil.which("workspace-status") == str(root / "workspace-status")
assert Path(shutil.which("workspace-stauts")).samefile(root / "workspace-status")
assert hashlib.sha256((root / "workspace-monitor.py").read_bytes()).hexdigest() == MONITOR_DIGEST
data = json.loads(subprocess.check_output(["workspace-status", "--format", "json"], timeout=10))
assert data["schema_version"] == 1 and "processes" not in data
assert data["cpu"]["status"] == data["memory"]["status"] == data["disk"]["status"] == "fresh"
assert data["gpus_status"] == ("fresh" if environment == "gpu" else "none")
assert len(data["gpus"]) == int(environment == "gpu")
text = subprocess.check_output(["workspace-status", "--format", "text"], text=True, timeout=10)
assert all(word in text for word in ("CPU", "内存", "个人盘", "进程"))
assert ("显存" in text) == (environment == "gpu")

master, slave = pty.openpty()
fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 96, 0, 0))
proc = subprocess.Popen(["workspace-stauts"], env=dict(os.environ, TERM="xterm-256color"),
                        stdin=slave, stdout=slave, stderr=slave)
os.close(slave)
try:
    output = b""
    deadline = time.monotonic() + 9
    while time.monotonic() < deadline and proc.poll() is None:
        if select.select([master], [], [], 0.2)[0]:
            output += os.read(master, 16384)
            if "工作区资源监控".encode() in output:
                os.write(master, b"q")
                break
    assert proc.wait(timeout=5) == 0
    assert b"\x1b" in output and b"Traceback" not in output and "工作区资源监控".encode() in output
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(master)
