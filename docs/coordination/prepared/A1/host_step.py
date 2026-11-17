#!/usr/bin/env python3
"""A1 host-only operation. Default is read-only. Never uses Kubernetes writes.

--execute imports exactly four reviewed images on this node, adds two hostname
entries and atomically switches the existing HTTPS gateway to an additive profile.
--rollback restores only this gateway switch and removes only our hosts block;
all images, databases and persistent data remain intact.
"""
import argparse
from contextlib import nullcontext
import fcntl
import grp
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from gateway_profile import render

CURRENT = Path("/etc/lab-portal")
HOSTS = Path("/etc/hosts")
UNIT = "lab-portal-gateway.service"
BLOCK = "\n# BEGIN LAB-CANDIDATE-A1\n10.0.0.179 coder-candidate.lab.internal idp-candidate.lab.internal\n# END LAB-CANDIDATE-A1\n"


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def run(args, **kwargs):
    return subprocess.run([str(x) for x in args], check=True, capture_output=True, timeout=300, **kwargs)


def replace_link(target):
    with tempfile.TemporaryDirectory(prefix=".candidate-switch-", dir=CURRENT.parent) as d:
        link = Path(d) / "link"
        link.symlink_to(target)
        link.replace(CURRENT)


def hosts_content(raw, add):
    if BLOCK in raw:
        raw = raw.replace(BLOCK, "")
    elif "BEGIN LAB-CANDIDATE-A1" in raw or "END LAB-CANDIDATE-A1" in raw:
        raise ValueError("hosts candidate block was edited")
    if add:
        for line in raw.splitlines():
            fields = line.split("#", 1)[0].split()
            if set(fields[1:]) & {"coder-candidate.lab.internal", "idp-candidate.lab.internal"}:
                raise ValueError("candidate hostname already exists outside this operation's block")
        raw += BLOCK
    return raw


def atomic_hosts(raw):
    st = HOSTS.stat()
    with tempfile.NamedTemporaryFile(mode="w", dir=HOSTS.parent, prefix=".candidate-hosts-", delete=False) as f:
        temp = Path(f.name)
        f.write(raw)
    try:
        os.chmod(temp, st.st_mode & 0o777)
        os.chown(temp, st.st_uid, st.st_gid)
        temp.replace(HOSTS)
    finally:
        temp.unlink(missing_ok=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", required=True, type=Path)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--execute", action="store_true")
    g.add_argument("--rollback", action="store_true")
    a = ap.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("run in the administrator terminal; no password is accepted here")
    bundle = a.bundle.resolve(strict=True)
    # These hashes bind the local, reviewed operational inputs. The CA signing
    # private key is deliberately not in this list or in this deployment bundle.
    expected = json.loads((bundle / "HOST-INPUTS.json").read_text())
    for p, digest in expected.items():
        # Rollback does not need app images or the candidate leaf key. Their
        # deletion/rotation must not prevent restoring the preserved old gateway.
        if a.rollback and Path(p) != bundle / "PLAN.json":
            continue
        if sha(Path(p)) != digest:
            raise SystemExit("reviewed host input changed: " + str(p))
    plan = json.loads((bundle / "PLAN.json").read_text())
    base, dest = Path(plan["gateway_base_release"]), Path(plan["gateway_new_release"])
    if CURRENT.resolve(strict=True) not in (base, dest):
        raise SystemExit("gateway current release no longer belongs to this reviewed operation")
    if sha(base / "caddy.json") != plan["gateway_base_sha256"]:
        raise SystemExit("gateway base config changed")
    gid = grp.getgrnam("lab-portal-gateway").gr_gid
    lock_context = Path("/run/lock/lab-candidate-a1.lock").open("w") if (a.execute or a.rollback) else nullcontext(None)
    with lock_context as lock:
        if lock is not None:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if a.rollback:
            if CURRENT.resolve(strict=True) == dest:
                replace_link(base)
                run(["systemctl", "restart", UNIT])
                run(["systemctl", "is-active", "--quiet", UNIT])
            atomic_hosts(hosts_content(HOSTS.read_text(), False))
            print("candidate gateway rolled back; database, images, volumes and old routes retained")
            return
        raw = (base / "caddy.json").read_bytes()
        cfg = render(raw, plan, dest / "candidate.crt", dest / "candidate.key")
        new_hosts = hosts_content(HOSTS.read_text(), True)
        pk = json.loads((bundle / "evidence/candidate-pki.json").read_text())
        cert, key = Path(pk["leaf_certificate"]), Path(pk["leaf_key_source"])
        for host in ("coder-candidate.lab.internal", "idp-candidate.lab.internal", "probe.apps.coder-candidate.lab.internal"):
            run(["openssl", "verify", "-CAfile", bundle / "candidate-ca.crt", "-purpose", "sslserver", "-verify_hostname", host, cert])
        certpub = run(["openssl", "x509", "-in", cert, "-pubkey", "-noout"]).stdout
        keypub = run(["openssl", "pkey", "-in", key, "-pubout"]).stdout
        if certpub != keypub:
            raise ValueError("candidate key/certificate mismatch")
        imports = json.loads((bundle / "image-imports.json").read_text())
        for image, item in imports.items():
            if sha(Path(item["archive"])) != item["archive_sha256"]:
                raise ValueError("image archive checksum changed: " + image)
        run(["systemctl", "is-active", "--quiet", UNIT])
        if not a.execute:
            print(json.dumps({"read_only": True, "images": list(imports), "old_routes_preserved": True,
                              "gateway_restart": True, "ca_signing_key_deployed": False,
                              "candidate_release": str(dest)}))
            return
        # Import accepted OCI archives only. No shared image cleanup or registry
        # operations. --base-name handles the Keycloak archive's partial ref r11.
        for image, item in imports.items():
            cmd = ["ctr", "--namespace", "k8s.io", "images", "import", "--local", "--platform", "linux/amd64", "--digests", "--base-name", image.split("@", 1)[0]]
            run([*cmd, item["archive"]])
            listing = run(["ctr", "--namespace", "k8s.io", "images", "list"]).stdout.decode()
            # --digests should create this exact alias; fail rather than guessing
            # a tag or silently substituting an image's config ID for its digest.
            if not any(line.split()[0] == image and line.split()[2] == "sha256:" + item["sha256"] for line in listing.splitlines()[1:] if line.split()):
                raise ValueError("exact imported manifest alias missing: " + image)
        if not dest.exists():
            with tempfile.TemporaryDirectory(prefix=".candidate-stage-", dir=base.parent) as t:
                staged = Path(t) / "gateway"
                staged.mkdir(mode=0o750)
                os.chown(staged, 0, gid)
                for child in base.iterdir():
                    if child.name != "caddy.json":
                        (staged / child.name).symlink_to(child)
                shutil.copyfile(cert, staged / "candidate.crt")
                shutil.copyfile(key, staged / "candidate.key")
                (staged / "caddy.json").write_text(json.dumps(cfg, indent=2) + "\n")
                for name in ("candidate.crt", "candidate.key", "caddy.json"):
                    os.chown(staged / name, 0, gid)
                    os.chmod(staged / name, 0o640)
                staged.rename(dest)
        if json.loads((dest / "caddy.json").read_text()) != cfg:
            raise ValueError("existing staged candidate differs from the reviewed profile")
        run([dest / "caddy", "validate", "--config", dest / "caddy.json"])
        previous, hosts_before = CURRENT.resolve(strict=True), HOSTS.read_text()
        try:
            atomic_hosts(new_hosts)
            replace_link(dest)
            run(["systemctl", "restart", UNIT])
            run(["systemctl", "is-active", "--quiet", UNIT])
            # A forbidden bootstrap POST provides a TLS and route probe even
            # before any application has started. Never bypass verification.
            result = run(["curl", "--noproxy", "*", "--silent", "--show-error", "--max-time", "10", "--cacert", bundle / "candidate-ca.crt", "--resolve", "coder-candidate.lab.internal:443:10.0.0.179", "-X", "POST", "-o", "/dev/null", "-w", "%{http_code}", "https://coder-candidate.lab.internal/api/v2/users/first"])
            if result.stdout != b"403":
                raise ValueError("candidate gateway TLS/bootstrap guard probe failed")
        except BaseException:
            replace_link(previous)
            atomic_hosts(hosts_before)
            run(["systemctl", "restart", UNIT])
            raise
        record = {"host_phase_completed": True, "old_release": str(previous), "new_release": str(dest),
                  "images": list(imports), "candidate_ca_public_sha256": pk["ca_public_sha256"],
                  "cluster_applications_deployed": False, "old_routes_preserved": True}
        rp = bundle / "evidence/host-executed.json"
        rp.write_text(json.dumps(record, indent=2) + "\n")
        rp.chmod(0o600)
        os.chown(rp, bundle.stat().st_uid, bundle.stat().st_gid)
        print("candidate host preparation complete; application deployment and account bootstrap still pending")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        # Command output can include private config data; retain locally only.
        raise SystemExit("host operation failed (exit " + str(e.returncode) + "); review locally without publishing private output")
