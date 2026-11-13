#!/usr/bin/env python3
"""Opt-in local Docker verification. Uses only test-owned named volumes/keys.

No registry push, Kubernetes access, host directory bind mount, or remote engine.
Fixture provisioning runs a separate root process to simulate the storage admin;
the workspace under test always runs non-root with all capabilities dropped.
"""
import argparse
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid

UID, GID = 10042, 10043


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], check=True, text=True, capture_output=True, timeout=120, **kwargs).stdout.strip()


def require_local_engine():
    if not shutil.which("docker"):
        raise RuntimeError("Docker CLI and a local Linux engine are required; image verification not run")
    # DOCKER_CONTEXT takes precedence over DOCKER_HOST in the Docker CLI.
    selected_context = os.environ.get("DOCKER_CONTEXT")
    endpoint = os.environ.get("DOCKER_HOST")
    if selected_context or not endpoint:
        context = json.loads(docker("context", "inspect", *([selected_context] if selected_context else [])))[0]
        endpoint = context["Endpoints"]["docker"]["Host"]
    if not endpoint.startswith("unix://"):
        raise RuntimeError("only a local Unix-socket Docker engine is permitted")
    server = json.loads(docker("version", "--format", "{{json .Server}}"))
    if not server or server.get("Os") != "linux":
        raise RuntimeError("a running local Linux Docker engine is required")


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


PROVISION = r'''
import json, os, pathlib, subprocess, sys
data = json.load(sys.stdin)
home, auth, hosts = map(pathlib.Path, ["/fixture/home", "/fixture/auth", "/fixture/hosts"])
home.chmod(0o700)
os.chown(home, data["uid"], data["gid"])
for directory in [auth, hosts]:
    directory.chmod(0o750)
    os.chown(directory, 0, data["gid"])
key = auth / "authorized_keys"
key.write_text(data["publicKey"])
key.chmod(0o440)
os.chown(key, 0, data["gid"])
host = hosts / "ssh_host_ed25519_key"
subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(host)], check=True)
host.chmod(0o440)
os.chown(host, 0, data["gid"])
print(host.with_suffix(".pub").read_text().strip())
'''

PROBE = r'''
set -eu
test "$(id -u)" = 10042
test "$(id -g)" = 10043
test "$(id -un)" = dev
test "$HOME" = /home/dev
test "$(umask)" = 0077
for tool in bash tar gzip curl git python3 ps ssh; do command -v "$tool" >/dev/null; done
python3 - <<'PY'
import ctypes, os, pathlib, platform
assert platform.machine() == 'x86_64'
assert pathlib.Path('/etc/debian_version').is_file()
assert tuple(map(int, os.confstr('CS_GNU_LIBC_VERSION').split()[1].split('.'))) >= (2,28)
assert tuple(map(int, platform.release().split('-')[0].split('.')[:2])) >= (4,18)
ctypes.CDLL('libstdc++.so.6')
assert b'GLIBCXX_3.4.25' in pathlib.Path('/usr/lib/x86_64-linux-gnu/libstdc++.so.6').read_bytes()
status = dict(line.split(':',1) for line in pathlib.Path('/proc/self/status').read_text().splitlines() if ':' in line)
assert int(status['CapEff'].strip(),16) == 0
assert status['NoNewPrivs'].strip() == '1'
assert os.statvfs('/').f_flag & os.ST_RDONLY
PY
'''


def main():
    if sys.flags.optimize:
        raise RuntimeError("verification requires Python assertions; disable optimization")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="already-built local image ID sha256:...; never pulls")
    args = parser.parse_args()
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", args.image):
        parser.error("--image must be an existing immutable local image ID")
    require_local_engine()
    for tool in ["ssh", "ssh-keygen", "sftp"]:
        if not shutil.which(tool):
            raise RuntimeError(f"native {tool} is required")
    image = json.loads(docker("image", "inspect", args.image))[0]
    assert (image["Os"], image["Architecture"]) == ("linux", "amd64")
    token = "lab-image-" + uuid.uuid4().hex[:12]
    volumes = {name: token + "-" + name for name in ["home", "auth", "hosts"]}
    container = token + "-workspace"
    created = []
    running = False
    root = Path(__file__).resolve().parents[2]
    (root / "target").mkdir(exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="image-smoke-", dir=root / "target") as directory:
            directory = Path(directory)
            client = directory / "client"
            wrong = directory / "wrong"
            for key in [client, wrong]:
                subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
            for volume in volumes.values():
                docker("volume", "create", volume)
                created.append(volume)
            fixture_mounts = []
            for name in volumes:
                fixture_mounts += ["--mount", f"type=volume,src={volumes[name]},dst=/fixture/{name}"]
            host_public = docker("run", "--rm", "--name", token + "-provision", "-i", "--pull=never", "--platform=linux/amd64", "--read-only",
                                 "--user", "0:0", "--cap-drop=ALL", "--cap-add=CHOWN", "--security-opt", "no-new-privileges=true",
                                 "--tmpfs", "/tmp:rw,nosuid,nodev,size=16m", *fixture_mounts,
                                 "--entrypoint", "python3", args.image, "-c", PROVISION,
                                 input=json.dumps({"uid": UID, "gid": GID, "publicKey": client.with_suffix(".pub").read_text()}))
            known_hosts = directory / "known_hosts"
            known_hosts.write_text("lab-image-test " + " ".join(host_public.split()[:2]) + "\n")

            def start():
                nonlocal running
                docker("run", "-d", "--name", container, "--pull=never", "--platform=linux/amd64",
                       "--read-only", "--user", f"{UID}:{GID}", "--cap-drop=ALL", "--security-opt", "no-new-privileges=true",
                       "--env", f"LAB_WORKSPACE_UID={UID}", "--env", f"LAB_WORKSPACE_GID={GID}",
                       "--mount", f"type=volume,src={volumes['home']},dst=/home/dev,volume-nocopy",
                       "--mount", f"type=volume,src={volumes['auth']},dst=/etc/lab-workspace/authorized-keys,readonly",
                       "--mount", f"type=volume,src={volumes['hosts']},dst=/etc/lab-workspace/hostkeys,readonly",
                       "--tmpfs", f"/run/lab-workspace:rw,nosuid,nodev,noexec,uid={UID},gid={GID},mode=0700,size=16m",
                       "--tmpfs", f"/tmp:rw,nosuid,nodev,uid={UID},gid={GID},mode=1777,size=128m",
                       "--tmpfs", f"/scratch:rw,nosuid,nodev,uid={UID},gid={GID},mode=0700,size=64m",
                       "--publish", "127.0.0.1::2222", args.image)
                running = True
                info = json.loads(docker("inspect", container))[0]
                port = info["NetworkSettings"]["Ports"]["2222/tcp"][0]["HostPort"]
                return port

            def ssh_options(port, key=client):
                return ["-F", "/dev/null", "-i", str(key), "-p", str(port), "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
                        "-o", "BatchMode=yes", "-o", "ConnectTimeout=2", "-o", "StrictHostKeyChecking=yes",
                        "-o", "HostKeyAlias=lab-image-test", "-o", f"UserKnownHostsFile={known_hosts}"]

            def ssh(port, script, user="dev", key=client, check=True):
                return subprocess.run(["ssh", *ssh_options(port, key), f"{user}@127.0.0.1", "bash", "-s"],
                                      input=script, text=True, capture_output=True, timeout=15, check=check)

            port = start()
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                result = ssh(port, "true\n", check=False)
                if result.returncode == 0:
                    break
                time.sleep(0.5)
            else:
                logs = subprocess.run(["docker", "logs", container], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, timeout=15, check=True)
                raise RuntimeError("SSH startup/login failed: " + result.stderr + "\n" + logs.stdout)
            probe = ssh(port, PROBE + "\nprintf 'retained checkpoint' > /home/dev/checkpoint\nprintf scratch > /scratch/temporary\n", check=False)
            if probe.returncode:
                raise RuntimeError("SSH workspace probe failed: " + probe.stderr)
            assert ssh(port, "true", user="root", check=False).returncode != 0
            assert ssh(port, "true", key=wrong, check=False).returncode != 0
            config = docker("exec", container, "/usr/sbin/sshd", "-T", "-f", "/run/lab-workspace/runtime/sshd_config")
            for setting in ["passwordauthentication no", "kbdinteractiveauthentication no", "permitrootlogin no", "authenticationmethods publickey", "allowtcpforwarding local", "allowstreamlocalforwarding no"]:
                assert setting in config, setting
            sftp_options = ssh_options(port)
            sftp_options[sftp_options.index("-p")] = "-P"
            subprocess.run(["sftp", *sftp_options, "-b", "-", "dev@127.0.0.1"], input="ls /home/dev\n", text=True, capture_output=True, check=True, timeout=15)

            # Actual VS Code-style loopback TCP forwarding, not just config inspection.
            docker("exec", "-d", container, "python3", "-m", "http.server", "34567", "--bind", "127.0.0.1", "--directory", "/home/dev")
            local_port = free_port()
            tunnel = subprocess.Popen(["ssh", *ssh_options(port), "-o", "ExitOnForwardFailure=yes", "-N", "-L", f"127.0.0.1:{local_port}:127.0.0.1:34567", "dev@127.0.0.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(30):
                    try:
                        connection = http.client.HTTPConnection("127.0.0.1", local_port, timeout=2)
                        connection.request("GET", "/checkpoint")
                        response = connection.getresponse()
                        assert response.status == 200 and response.read() == b"retained checkpoint"
                        connection.close()
                        break
                    except (OSError, http.client.HTTPException):
                        time.sleep(0.2)
                else:
                    raise RuntimeError("loopback TCP forwarding failed")
            finally:
                tunnel.terminate()
                tunnel.wait(timeout=5)
            docker("rm", "-f", container)
            running = False
            port = start()
            # A successful strictly pinned SSH reconnect also verifies persistent HostKey.
            for _ in range(60):
                result = ssh(port, PROBE + "\ntest \"$(cat /home/dev/checkpoint)\" = 'retained checkpoint'\ntest ! -e /scratch/temporary\n", check=False)
                if result.returncode == 0:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("recreation, HostKey or personal data retention check failed")
            print("Linux amd64, non-root NSS identity, SSH/SFTP, denied root/unknown key, auth policy, VS Code tools/loopback forwarding, HostKey and home retention verified.")
            print("An actual VS Code GUI Remote-SSH connection still requires manual acceptance.")
    finally:
        subprocess.run(["docker", "rm", "-f", token + "-provision"], capture_output=True)
        if running:
            subprocess.run(["docker", "rm", "-f", container], capture_output=True)
        for volume in reversed(created):
            subprocess.run(["docker", "volume", "rm", volume], capture_output=True)


if __name__ == "__main__":
    main()
