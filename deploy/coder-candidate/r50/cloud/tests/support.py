"""Shared isolated fixture helpers for the W4 R50 WebDAV and Nextcloud tests."""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import shutil
import socket
import ssl
import subprocess
import tempfile
import time

import requests

ROOT = pathlib.Path(__file__).resolve().parents[1]
NFS_HOST = "172.21.65.149"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ctl = load_module("exchange_ctl", ROOT / "tools" / "exchange_ctl.py")
nc = load_module("nextcloud_external", ROOT / "tools" / "nextcloud_external.py")
revoke = load_module("exchange_revoke", ROOT / "tools" / "exchange_revoke.py")


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def make_certs(directory, dns_names=()):
    directory = pathlib.Path(directory)
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
        "-keyout", str(directory / "ca.key"), "-out", str(directory / "ca.crt"),
        "-days", "2", "-subj", "/CN=W4 Exchange Test CA",
        "-addext", "basicConstraints=critical,CA:TRUE",
        "-addext", "keyUsage=critical,keyCertSign,cRLSign",
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    config = directory / "server.cnf"
    alt = ["DNS.1=localhost", "IP.1=127.0.0.1"] + [
        "DNS.%d=%s" % (index + 2, name) for index, name in enumerate(dns_names)
    ]
    config.write_text(
        "[req]\ndistinguished_name=dn\nreq_extensions=ext\nprompt=no\n"
        "[dn]\nCN=localhost\n[ext]\nsubjectAltName=@alt\n"
        "[alt]\n" + "\n".join(alt) + "\n"
    )
    subprocess.run([
        "openssl", "req", "-newkey", "rsa:2048", "-nodes",
        "-keyout", str(directory / "server.key"), "-out", str(directory / "server.csr"),
        "-config", str(config),
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([
        "openssl", "x509", "-req", "-in", str(directory / "server.csr"),
        "-CA", str(directory / "ca.crt"), "-CAkey", str(directory / "ca.key"),
        "-CAcreateserial", "-out", str(directory / "server.crt"), "-days", "2",
        "-extfile", str(config), "-extensions", "ext",
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return directory / "ca.crt", directory / "server.crt", directory / "server.key"


def install_test_resolve(case, hostname):
    php = case.instance / "php"
    real = case.instance / "php.real"
    if not real.exists():
        php.rename(real)
    php.write_text(
        "#!/bin/bash\nset -eu\n"
        'p=$(dirname "$(realpath "$0")")\n'
        'export W4_EXCHANGE_TEST_RESOLVE=' + hostname + ':8443:127.0.0.1\n'
        'exec "$p/php.real" "$@"\n'
    )
    php.chmod(0o755)


def install_lab_exchange_app(case):
    source = ROOT / "nextcloud" / "apps" / "lab_exchange_dav"
    target = case.instance / "nextcloud" / "apps" / "lab_exchange_dav"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source, target)
    case.occ("app:enable", "lab_exchange_dav")


def trust_bundle(ca_path, destination):
    system = "/etc/ssl/certs/ca-certificates.crt"
    if not pathlib.Path(system).is_file():
        system = ssl.get_default_verify_paths().cafile
    if not system or not pathlib.Path(system).is_file():
        raise RuntimeError("system CA bundle is unavailable")
    pathlib.Path(destination).write_bytes(pathlib.Path(system).read_bytes() + b"\n" + pathlib.Path(ca_path).read_bytes())
    return pathlib.Path(destination)


def mountinfo(data_dir, destination, source, root="/"):
    pathlib.Path(destination).write_text(
        "100 1 0:50 %s %s rw,relatime - nfs4 %s rw\n" % (root, data_dir, source)
    )
    return pathlib.Path(destination)


def make_state(workdir, fixture_path, storage_id, *, options_path=None, extra_options=None, test_base=None):
    workdir = pathlib.Path(workdir)
    base = json.loads((ROOT / "examples" / "options.active.json").read_text())
    if options_path:
        base = json.loads(pathlib.Path(options_path).read_text())
    base.update(extra_options or {})
    if test_base:
        base["test_nextcloud_base_url"] = test_base
    options = workdir / "options.json"
    options.write_text(json.dumps(base))
    state = workdir / "state"
    previous = os.environ.get("W4_EXCHANGE_TEST_MODE")
    if test_base:
        os.environ["W4_EXCHANGE_TEST_MODE"] = "1"
    try:
        ctl.render_state(fixture_path, storage_id, options, state)
    finally:
        if test_base:
            if previous is None:
                os.environ.pop("W4_EXCHANGE_TEST_MODE", None)
            else:
                os.environ["W4_EXCHANGE_TEST_MODE"] = previous
    return state


def make_single_state(workdir, record_path=None, expected_path=None):
    workdir = pathlib.Path(workdir)
    record = record_path or (ROOT / "examples" / "single-record.json")
    expected = expected_path or (ROOT / "examples" / "single-expected.json")
    state = workdir / "state"
    ctl.render_single(record, expected, ROOT / "examples" / "options.production.json", state)
    return state


class Service:
    def __init__(self, workdir, state, data_dir, ca_path, cert_path, key_path, log_name="service.log", port=None):
        self.workdir = pathlib.Path(workdir)
        self.state = pathlib.Path(state)
        self.data = pathlib.Path(data_dir)
        self.ca = pathlib.Path(ca_path)
        self.cert = pathlib.Path(cert_path)
        self.key = pathlib.Path(key_path)
        self.port = port or free_port()
        self.log = self.workdir / log_name
        self.proc = None
        self._log_handle = None
        self.plan = json.loads((self.state / "plan.json").read_text())
        self.volume_handle = self.plan["exchange"]["volume_handle"]
        self.prefix = "/" + json.loads((self.state / "auth.json").read_text())["nc_uid"] + "/" + json.loads((self.state / "auth.json").read_text())["storage_id"]
        self.username = json.loads((self.state / "nextcloud-credential.json").read_text())["username"]
        self.password = json.loads((self.state / "nextcloud-credential.json").read_text())["password"]
        self.base = "https://127.0.0.1:%d" % self.port
        self.base_url = self.base + self.prefix + "/"

    def start(self, *, mountinfo_override=True):
        self.data.mkdir(parents=True, exist_ok=True)
        os.chmod(self.data, 0o700)
        info = mountinfo(
            self.data, self.workdir / ("mountinfo-" + str(self.port)),
            NFS_HOST + ":/" + self.volume_handle + "/files", root="/",
        )
        binary = pathlib.Path(os.environ.get("W4_EXCHANGE_BIN", str(ROOT / "bin" / "exchange-dav")))
        env = dict(os.environ)
        args = [
            str(binary), "--listen=127.0.0.1:%d" % self.port,
            "--data-dir=" + str(self.data), "--auth-file=" + str(self.state / "auth.json"),
            "--tls-cert=" + str(self.cert), "--tls-key=" + str(self.key),
            "--mountinfo-file=" + str(info),
            "--expected-fstype=nfs4", "--expected-source=" + self.volume_handle,
            "--expected-uid=%d" % os.geteuid(),
        ]
        if mountinfo_override:
            env["W4_EXCHANGE_TEST_MOUNTINFO"] = "1"
        self._log_handle = self.log.open("ab")
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=self._log_handle, env=env)
        for _ in range(150):
            if self.proc.poll() is not None:
                self._close_log()
                raise RuntimeError("exchange-dav exited early: " + self.log.read_text(errors="replace")[-1000:])
            try:
                response = requests.get(self.base + "/healthz", verify=str(self.ca), timeout=1)
                if response.status_code == 200:
                    return self
            except Exception:
                pass
            time.sleep(0.1)
        self.stop(kill=True)
        raise RuntimeError("exchange-dav did not become healthy")

    def stop(self, kill=False):
        if self.proc and self.proc.poll() is None:
            if kill:
                self.proc.kill()
            else:
                self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
        self._close_log()
        self.proc = None

    def _close_log(self):
        if self._log_handle is not None:
            self._log_handle.close()
            self._log_handle = None

    def verify(self):
        return str(self.ca)

    def auth(self):
        return (self.username, self.password)


class LocalServiceAdapters:
    """Loopback adapters for the revocation unit and isolated Nextcloud tests."""

    def __init__(self, service, *, occ=None, probe_path="from-workspace.txt",
                 nextcloud_base=None, old_session=None, other_session=None,
                 other_user="nc-2", mounts=None):
        self.service = service
        self.occ = occ
        self.probe_path = probe_path
        self.nextcloud_base = nextcloud_base
        self.old_session = old_session
        self.other_session = other_session
        self.other_user = other_user
        self.mounts = list(mounts or [])
        self.retired = False

    def publish_disabled(self, auth, *, timeout):
        # The local service already reads state/auth.json, which ctl.revoke_state
        # replaced atomically; production adapters patch the auth Secret here.
        return None

    def confirm_disabled(self, expected_auth, old_credential, *, timeout):
        try:
            secret_auth = json.loads((self.service.state / "auth.json").read_text())
        except Exception:
            return None
        response = requests.get(
            self.service.base_url + self.probe_path,
            auth=(old_credential["username"], old_credential["password"]),
            verify=str(self.service.ca), timeout=max(0.2, min(2.0, timeout)),
        )
        return {
            "secret_auth": secret_auth,
            "desired_replicas": 1,
            "ready_replicas": 1,
            "old_credential_statuses": [response.status_code],
        }

    def list_mounts(self, *, timeout):
        if self.occ is None:
            return list(self.mounts)
        return json.loads(self.occ(["files_external:list", "--output=json"]).stdout)

    def delete_mount(self, mount_id, *, timeout):
        if self.occ is None:
            self.mounts = [m for m in self.mounts if str(m.get("mount_id")) != str(mount_id)]
            return
        self.occ(["files_external:delete", str(mount_id), "--yes"])

    def disable_account(self, user, *, timeout):
        self.occ(["user:disable", user])

    def confirm_account_disabled(self, user, *, timeout):
        if self.occ is None or self.old_session is None or self.nextcloud_base is None:
            return None
        old = self.old_session.get(self.nextcloud_base + "/remote.php/dav/files/" + user + "/", timeout=20)
        other = None
        if self.other_session is not None:
            other = self.other_session.get(
                self.nextcloud_base + "/remote.php/dav/files/" + self.other_user + "/", timeout=20)
        evidence = {"disabled": old.status_code in (401, 403),
                    "old_session_statuses": [old.status_code]}
        if other is not None:
            evidence["other_session_status"] = other.status_code
        return evidence if evidence["disabled"] else None

    def retire_dav(self, grant, *, timeout):
        self.service.stop()
        self.retired = True

    def confirm_dav_retired(self, grant, *, timeout):
        if not self.retired:
            return None
        return {
            "deployment_present": False,
            "service_present": False,
            "auth_secret_present": False,
            "pods_holding_claim": 0,
        }


def temp_workspace(prefix="w4-r50-"):
    return pathlib.Path(tempfile.mkdtemp(prefix=prefix))


def cleanup(path):
    shutil.rmtree(path, ignore_errors=True)
