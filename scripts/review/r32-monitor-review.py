#!/usr/bin/env python3
"""Focused R32 review; only synthetic files, PTY doubles and an owned short CPU child."""
import argparse
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import pty
import select
import shlex
import stat
import struct
import subprocess
import sys
import tempfile
import termios
import time
from types import SimpleNamespace
from unittest.mock import patch


def load(path):
    spec = importlib.util.spec_from_file_location("r32_review_monitor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--w1", type=Path, default=Path("/home/jay1an/coder/worktrees/w1-platform-storage"))
    parser.add_argument("--w3", type=Path, default=Path("/home/jay1an/coder/worktrees/w3-round6-joint"))
    parser.add_argument("--terraform", default="/home/jay1an/coder/toolchain/bin/terraform")
    parser.add_argument("--out", type=Path, default=Path("target/review-r32-monitor/review.json"))
    args = parser.parse_args()
    monitor_path = args.w1 / "deploy/workspace-observability-r31/workspace-monitor.py"
    module = load(monitor_path)
    results = []

    def check(name, callback):
        try:
            passed, evidence = callback()
        except Exception as exc:
            passed, evidence = False, {"error": type(exc).__name__ + ": " + str(exc)[:500]}
        results.append({"check": name, "passed": bool(passed), "evidence": evidence})

    with tempfile.TemporaryDirectory(prefix="r32-review-") as directory:
        root = Path(directory)
        tool = root / "nvidia-smi"
        gpu_rows = ["GPU-allowed, Tesla T4, 15360, 100, 47", "GPU-other, Tesla T4, 15360, 200, 70"]

        def gpu_tool(rows):
            tool.write_text("#!/bin/sh\nprintf '%s\\n' " + " ".join(shlex.quote(row) for row in rows) + "\n")
            tool.chmod(0o755)
            return str(tool)

        document = {
            "collected_at": "synthetic", "expected_gpus": 1,
            "cpu": {"status": "fresh", "limit_vcpu": 2, "usage_vcpu": 0.1, "usage_percent_of_limit": 5},
            "memory": {"status": "fresh", "limit_bytes": 1024**3, "used_bytes": 1024**2, "includes_cache": True},
            "disk": {"status": "fresh", "path": "/home/synthetic", "total_bytes": 1024**3,
                     "used_bytes": 1024**2, "available_bytes": 1024**3 - 1024**2},
        }

        def process_cpu():
            child = subprocess.Popen([sys.executable, "-c", "import time\nend=time.monotonic()+1.1\nwhile time.monotonic()<end: pass"])
            try:
                module.LAST = {}
                def collect():
                    processes = [p for p in module.read_processes() if p["pid"] == child.pid]
                    return module.collect(processes, 1024**3, 2, 0, "/missing-r32-tool", "synthetic")["processes"][0]
                first = collect()
                time.sleep(0.3)
                second = collect()
                delta = second["ticks"] - first["ticks"]
                return delta > 0 and second["cpu_percent"] > 0, {"tick_delta": delta, "cpu_percent": second["cpu_percent"]}
            finally:
                if child.poll() is None:
                    child.terminate()
                child.wait(timeout=3)
        check("successive-process-CPU-samples", process_cpu)

        def gpu_hidden():
            state, devices = module.status.read_gpus(1, gpu_tool(gpu_rows))
            rendered = module.render_text(document, {"processes": [], "gpus_status": state, "gpus": devices})
            return "GPU-other" not in rendered and "GPU-allowed" not in rendered, {"status": state, "leaked_other_GPU": "GPU-other" in rendered}
        check("mismatched-GPUs-not-rendered", gpu_hidden)

        def unavailable():
            rendered = module.render_text(document, {"processes": [], "gpus_status": "unavailable", "gpus": []})
            return "未分配" not in rendered, {"unassigned_label": "未分配" in rendered}
        check("unavailable-not-unassigned", unavailable)

        def tui_gpu():
            class Window:
                def __init__(self): self.lines = []
                def nodelay(self, *_): pass
                def timeout(self, *_): pass
                def erase(self): self.lines = []
                def getmaxyx(self): return 30, 1000
                def addnstr(self, row, column, value, *extra): self.lines.append(value)
                def refresh(self): pass
                def getch(self): return ord("q")
            window = Window()
            options = SimpleNamespace(cgroup_root=str(root), home=str(root), expected_gpus=1,
                                      interval=0, gpu_tool=gpu_tool(gpu_rows[:1]), volume="synthetic")
            with patch.object(module.curses, "curs_set"), patch.object(module.status, "sample", return_value=document), patch.object(module, "read_processes", return_value=[]):
                module.tui(window, options)
            rendered = "\n".join(window.lines)
            return "47" in rendered and "GPU-allowed" in rendered, {"utilization_visible": "47" in rendered, "GPU_visible": "GPU-allowed" in rendered}
        check("TUI-shows-GPU-utilization", tui_gpu)

        def unknown_limit():
            rendered = module.render_text({**document, "memory": {"status": "unknown"}}, {"processes": [], "gpus_status": "none", "gpus": []})
            return "无上限" not in rendered, {"unlimited_label": "无上限" in rendered}
        check("unknown-memory-not-unlimited", unknown_limit)

        def two_gpu_rows():
            class Window:
                def __init__(self): self.lines = {}
                def nodelay(self, *_): pass
                def timeout(self, *_): pass
                def erase(self): self.lines = {}
                def getmaxyx(self): return 30, 1000
                def addnstr(self, row, column, value, *extra): self.lines[row] = value
                def refresh(self): pass
                def getch(self): return ord("q")
            window = Window()
            options = SimpleNamespace(cgroup_root=str(root), home=str(root), expected_gpus=2,
                                      interval=0, gpu_tool=gpu_tool(gpu_rows), volume="synthetic")
            snapshot = {**document, "expected_gpus": 2}
            with patch.object(module.curses, "curs_set"), patch.object(module.status, "sample", return_value=snapshot), patch.object(module, "read_processes", return_value=[]):
                module.tui(window, options)
            visible = "\n".join(window.lines.values())
            names = [row.split(",", 1)[0] for row in gpu_rows]
            shown = [name in visible for name in names]
            return all(shown), {"assigned_GPU_rows_visible": shown, "mode": "final-drawn-screen-rows"}
        check("second-assigned-GPU-not-overwritten-by-process-table", two_gpu_rows)

        def small_pty():
            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 4, 40, 0, 0))
            process = subprocess.Popen([sys.executable, str(monitor_path), "--interval", "0.01"],
                                       stdin=slave, stdout=slave, stderr=slave,
                                       env={**os.environ, "TERM": "xterm", "EXPECTED_GPUS": "0"}, close_fds=True)
            os.close(slave)
            output = b""
            try:
                deadline = time.monotonic() + 0.3
                while time.monotonic() < deadline:
                    ready, _, _ = select.select([master], [], [], 0.05)
                    if ready:
                        try:
                            output += os.read(master, 65536)
                        except OSError:
                            break
                    if process.poll() is not None:
                        break
                if process.poll() is None:
                    os.write(master, b"q")
                process.wait(timeout=3)
                while select.select([master], [], [], 0)[0]:
                    try:
                        chunk = os.read(master, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    output += chunk
                return process.returncode == 0 and b"Traceback" not in output, {
                    "rows": 4, "columns": 40, "exit": process.returncode,
                    "traceback": b"Traceback" in output, "mode": "owned-real-PTY",
                }
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=3)
                os.close(master)
        check("small-terminal-does-not-crash-and-q-exits", small_pty)

        def watch():
            group = root / "cg"
            group.mkdir()
            for key, value in {"cgroup.controllers": "cpu memory", "cpu.max": "200000 100000",
                               "cpu.stat": "usage_usec 100", "memory.max": str(1024**3),
                               "memory.current": "100", "memory.stat": "file 0"}.items():
                (group / key).write_text(value)
            command = [sys.executable, "-u", str(monitor_path), "--watch", "--format", "json", "--interval", "0.01",
                       "--cgroup-root", str(group), "--home", directory, "--period", "0.05"]
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                try:
                    stdout, stderr = process.communicate(timeout=0.4)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    stdout, stderr = process.communicate(timeout=3)
                count = sum(1 for line in stdout.splitlines() if line.startswith("{"))
                return count >= 2, {"JSON_frames": count, "stderr": stderr[:180]}
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=3)
        check("non-TTY-watch-and-period-compatible", watch)

        workspace = args.w3 / "deploy/coder-pilot/workspace"
        def rendered_startup():
            config = root / "terraform"
            config.mkdir()
            (config / "scripts").symlink_to(workspace / "scripts", target_is_directory=True)
            source = (workspace / "main.tf").read_text()
            block = source.split('resource "coder_script" "workspace_startup" {', 1)[1].split("script       = ", 1)[1].split("\n}", 1)[0]
            (config / "main.tf").write_text("locals {\n startup = " + block + "\n}\n")
            result = subprocess.run([args.terraform, "console", "-no-color"], cwd=config,
                                    input="jsonencode(local.startup)\n", capture_output=True, text=True, timeout=15, check=True)
            startup = json.loads(json.loads(result.stdout))
            home = root / "render-home"
            bindir = root / "render-bin"
            home.mkdir()
            # Change only the hardcoded install directory to an owned temporary path.
            result = subprocess.run(["/bin/sh", "-s"], input=startup.replace("/tmp/coder-bin", str(bindir)),
                                    capture_output=True, text=True, env={**os.environ, "HOME": str(home)}, timeout=10)
            wrapper = bindir / "workspace-status"
            executable = wrapper.exists() and os.access(wrapper, os.X_OK)
            leaked_tail = wrapper.exists() and "WORKSPACE_STATUS_WRAPPER" in wrapper.read_text()
            profile = any((home / name).exists() for name in (".profile", ".bash_profile", ".bash_login"))
            return result.returncode == 0 and executable and profile and not leaked_tail, {
                "exit": result.returncode, "wrapper_mode": oct(stat.S_IMODE(wrapper.stat().st_mode)) if wrapper.exists() else None,
                "profile_created": profile, "wrapper_contains_heredoc_tail": leaked_tail,
            }
        check("actual-Terraform-startup-installs-executable-and-profile", rendered_startup)

        def profile_paths():
            home = root / "profile-home"
            home.mkdir()
            bindir = root / "profile-bin"
            bindir.mkdir()
            environment = {**os.environ, "HOME": str(home), "PATH": "/opt/node/bin:/opt/jupyterlab/bin:/usr/local/bin:/usr/bin:/bin"}
            subprocess.run([sys.executable, str(workspace / "scripts/ensure_cli_path.py"), str(home), str(bindir)],
                           capture_output=True, text=True, env=environment, check=True, timeout=5)
            # Exact non-root PATH reset previously read from the workspace image's /etc/profile.
            shell = 'PATH=/usr/local/bin:/usr/bin:/bin:/usr/local/games:/usr/games; export PATH; . "$HOME/.profile"; printf "%s" "$PATH"'
            result = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", shell], env=environment,
                                    capture_output=True, text=True, check=True, timeout=5)
            paths = result.stdout.split(":")
            return all(value in paths for value in (str(bindir), "/opt/node/bin", "/opt/jupyterlab/bin")), {
                "CLI_bin": str(bindir) in paths, "image_Node_bin": "/opt/node/bin" in paths,
                "image_Python_bin": "/opt/jupyterlab/bin" in paths, "mode": "synthetic-image-profile-reset",
            }
        check("login-restores-image-tool-paths-after-known-profile-reset", profile_paths)

    report = {"synthetic": True, "cluster_writes": False, "checks": results,
              "passed": sum(row["passed"] for row in results), "failed": sum(not row["passed"] for row in results)}
    args.out.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report["failed"] != 0)


if __name__ == "__main__":
    raise SystemExit(main())
