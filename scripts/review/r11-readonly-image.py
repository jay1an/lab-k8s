#!/usr/bin/env python3
"""Run one owned image in a private user/network namespace with a readonly root."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("spec", type=Path)
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    work = args.spec.resolve().parent
    assert os.getuid() == 0, "run through the ordinary-user Buildah namespace"
    mapping = Path("/proc/self/uid_map").read_text().splitlines()
    assert mapping[0].split()[:2] == ["0", "1000"], "refuse host root namespace"
    outer_network = json.loads((work / "outer-network.json").read_text())["network_namespace"]
    assert os.readlink("/proc/self/ns/net") != outer_network, "refuse host network"
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)
    root = work.parent
    base = ["buildah", "--storage-driver", "vfs", "--root", str(root / "build-store"),
            "--runroot", str(root / "build-runroot")]
    name = spec["name"]
    container = None
    proc = None
    result = {"name": name, "image": spec["image"], "readonly_root": spec.get("readonly", True),
              "private_user_namespace": True, "private_network_namespace": True, "cluster_write": False}
    runtime = root / "runc-state"
    runtime.mkdir(exist_ok=True, mode=0o700)
    bundle = work / (name + "-bundle")
    bundle.mkdir(mode=0o700)
    runc = ["runc", "--root", str(runtime)]
    try:
        image = json.loads(subprocess.check_output(base + ["inspect", "--type", "image", spec["image"]], text=True))
        settings = image["OCIv1"]["config"]
        container = subprocess.check_output(base + ["from", "--pull=never", "--name", name, spec["image"]], text=True).strip()
        filesystem = subprocess.check_output(base + ["mount", container], text=True).strip()
        subprocess.run(["runc", "spec", "--bundle", str(bundle)], check=True)
        config = json.loads((bundle / "config.json").read_text())
        config["root"] = {"path": filesystem, "readonly": spec.get("readonly", True)}
        process = config["process"]
        process["terminal"] = False
        process["args"] = spec.get("args", (settings.get("Entrypoint") or []) + (settings.get("Cmd") or []))
        process["cwd"] = settings.get("WorkingDir") or "/"
        uid = spec.get("uid", int(settings.get("User", "0").split(":")[0]))
        gid = spec.get("gid", int(settings.get("User", "0:0").split(":")[-1]))
        process["user"] = {"uid": uid, "gid": gid}
        process["noNewPrivileges"] = True
        process["capabilities"] = {k: [] for k in process["capabilities"]}
        env = {v.split("=", 1)[0]: v.split("=", 1)[1] for v in settings.get("Env", [])}
        env.update(spec.get("env", {}))
        process["env"] = [k + "=" + v for k, v in env.items()]
        config["linux"]["namespaces"] = [n for n in config["linux"]["namespaces"] if n["type"] not in ["network", "user"]]
        config["linux"].pop("resources", None)
        config["linux"].pop("cgroupsPath", None)
        config["mounts"] = [m for m in config["mounts"] if m["destination"] != "/sys/fs/cgroup"]
        for path, options in spec.get("tmpfs", {"/tmp": ["mode=1777", "size=64m"]}).items():
            config["mounts"].append({"destination": path, "type": "tmpfs", "source": "tmpfs",
                                     "options": ["nosuid", "nodev", "rw"] + options})
        for mount in spec.get("binds", []):
            source = Path(mount["source"]).resolve()
            assert source.is_relative_to(root), "only owned QA files can be mounted"
            config["mounts"].append({"destination": mount["destination"], "type": "bind", "source": str(source),
                                     "options": ["bind", "ro", "nosuid", "nodev"]})
        configfile = bundle / "config.json"
        configfile.write_text(json.dumps(config, indent=2) + "\n")
        configfile.chmod(0o600)
        log = work / (name + ".log")
        with log.open("x") as stream:
            log.chmod(0o600)
            proc = subprocess.Popen(runc + ["run", "--bundle", str(bundle), name], stdout=stream, stderr=subprocess.STDOUT)
            limit = time.monotonic() + spec.get("timeout", 25)
            checks = []
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            while time.monotonic() < limit:
                if proc.poll() is not None:
                    break
                if spec.get("http") or spec.get("tcp"):
                    try:
                        checks = []
                        for check in spec.get("http", []):
                            try:
                                response = opener.open(check["url"], timeout=1)
                            except urllib.error.HTTPError as response_error:
                                response = response_error
                            with response:
                                body = response.read()
                                ok = response.code == check.get("status", 200)
                                if "body" in check:
                                    ok = ok and body == check["body"].encode()
                                checks.append({"url": check["url"], "status": response.code, "passed": ok})
                        for check in spec.get("tcp", []):
                            with socket.create_connection((check["host"], check["port"]), timeout=1):
                                checks.append({"tcp": str(check["host"]) + ":" + str(check["port"]), "passed": True})
                        if checks and all(c["passed"] for c in checks):
                            break
                    except Exception:
                        pass
                time.sleep(0.25)
            http_checks = [c for c in checks if "url" in c]
            tcp_checks = [c for c in checks if "tcp" in c]
            expected_checks = len(spec.get("http", [])) + len(spec.get("tcp", []))
            result.update({"uid": uid, "gid": gid, "exit_before_cleanup": proc.poll(), "http": http_checks,
                           "tcp": tcp_checks,
                           "http_passed": bool(http_checks) and len(http_checks) == len(spec.get("http", []))
                           and all(c["passed"] for c in http_checks),
                           "readiness_passed": bool(checks) and len(checks) == expected_checks
                           and all(c["passed"] for c in checks)})
            if spec.get("after_ready"):
                if not result["readiness_passed"] or proc.poll() is not None:
                    raise RuntimeError("readiness incomplete; callback refused")
                callback = subprocess.run(spec["after_ready"], cwd=work, capture_output=True, text=True,
                                          timeout=spec.get("after_ready_timeout", 120))
                for suffix, content in [("stdout", callback.stdout), ("stderr", callback.stderr)]:
                    callback_log = work / (name + ".after-ready." + suffix)
                    callback_log.write_text(content)
                    callback_log.chmod(0o600)
                result["after_ready_exit"] = callback.returncode
                if callback.returncode:
                    raise RuntimeError("readiness callback failed; inspect its private logs")
    except Exception as error:
        result["error"] = str(error)
    finally:
        if proc is not None and proc.poll() is None:
            subprocess.run(runc + ["kill", name, "TERM"], capture_output=True)
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                subprocess.run(runc + ["kill", name, "KILL"], capture_output=True)
                proc.wait(timeout=8)
        if proc is not None:
            result["final_exit"] = proc.returncode
        subprocess.run(runc + ["delete", "--force", name], capture_output=True)
        if container:
            subprocess.run(base + ["umount", container], capture_output=True)
            removed = subprocess.run(base + ["rm", container], capture_output=True)
            result["build_container_removed"] = removed.returncode == 0
        out = work / (name + ".result.json")
        out.write_text(json.dumps(result, indent=2) + "\n")
        out.chmod(0o600)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
