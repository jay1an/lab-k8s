"""Exercise the worker CLI with a private test CA. Do not read the live gateway."""
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

CLOUD = "cloud.lab.apple1ab.site"
OLD = ["coder.lab.apple1ab.site", "idp.lab.apple1ab.site", "*.apps.lab.apple1ab.site"]
ADDRESS = "192.168.1.205:443"


def openssl(*args):
    subprocess.run(["openssl", *args], capture_output=True, timeout=15, check=True)


def issue(folder, name, hosts, signed=True):
    key, crt = folder / (name + ".key"), folder / (name + ".crt")
    req, ext = folder / (name + ".csr"), folder / (name + ".ext")
    ext.write_text("subjectAltName=" + ",".join("DNS:" + host for host in hosts)
                   + "\nbasicConstraints=CA:FALSE\nextendedKeyUsage=serverAuth\n")
    openssl("req", "-new", "-nodes", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-subj", "/CN=" + hosts[0], "-keyout", key, "-out", req)
    signer = ["-CA", folder / "ca.pem", "-CAkey", folder / "ca.key", "-CAcreateserial"]
    openssl("x509", "-req", "-in", req, "-out", crt, "-extfile", ext, "-days", "1",
            *(signer if signed else ["-signkey", key]))
    return {"certificate": str(crt), "key": str(key)}


def probe(folder, planner, caddy):
    ca = folder / "ca.pem"
    openssl("req", "-x509", "-nodes", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-subj", "/CN=R45 Test CA", "-addext", "basicConstraints=critical,CA:TRUE",
            "-keyout", folder / "ca.key", "-out", ca, "-days", "2")
    old = issue(folder, "old", OLD)
    cloud = issue(folder, "cloud", [CLOUD])
    intermediate = folder / "intermediate"
    intermediate.mkdir()
    policy = intermediate / "extensions"
    policy.write_text("basicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\n")
    openssl("req", "-new", "-nodes", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-subj", "/CN=R45 Intermediate", "-keyout", intermediate / "ca.key", "-out", intermediate / "ca.csr")
    openssl("x509", "-req", "-in", intermediate / "ca.csr", "-CA", ca, "-CAkey", folder / "ca.key",
            "-CAcreateserial", "-extfile", policy, "-out", intermediate / "ca.pem", "-days", "1")
    chain = issue(intermediate, "leaf", [CLOUD])
    leaf = Path(chain["certificate"])
    openssl("verify", "-CAfile", ca, "-untrusted", intermediate / "ca.pem", "-purpose", "sslserver", leaf)
    leaf.write_bytes(leaf.read_bytes() + (intermediate / "ca.pem").read_bytes())
    overlap = issue(folder, "overlap", [CLOUD, OLD[0]])
    untrusted = issue(folder, "untrusted", [CLOUD], signed=False)
    # Trust only the generated CA inside this process tree.
    env = dict(os.environ, SSL_CERT_FILE=str(ca), SSL_CERT_DIR=str(folder),
               HOME=str(folder), XDG_DATA_HOME=str(folder / "data"),
               XDG_CONFIG_HOME=str(folder / "config"))
    routes = [{"match": [{"host": [host]}], "terminal": True,
               "handle": [{"handler": "static_response", "body": str(i)}]}
              for i, host in enumerate(OLD)]
    failures = []
    for name, listen, pair in [
        ("target", ADDRESS, cloud), ("fullchain", ADDRESS, chain), ("overlap", ADDRESS, overlap),
        ("untrusted", ADDRESS, untrusted), ("other_address", "192.168.2.205:443", cloud),
        ("other_port", "192.168.1.205:4430", cloud),
    ]:
        server = {"listen": [listen], "automatic_https": {"disable": True},
                  "tls_connection_policies": [{"default_sni": OLD[0]}], "routes": routes}
        original = {"admin": {"disabled": True}, "apps": {
            "http": {"servers": {"private": server}},
            "tls": {"certificates": {"load_files": [old]}}}}
        path, output = folder / "original.json", folder / (name + ".json")
        path.write_text(json.dumps(original))
        result = subprocess.run([sys.executable, planner, "--caddy", path, "--cloud-cert",
                                 pair["certificate"], "--cloud-key", pair["key"], "--output", output],
                                capture_output=True, timeout=15, env=env)
        valid = result.returncode == 0 and output.is_file()
        safe = b"PRIVATE KEY" not in result.stdout + result.stderr and json.loads(path.read_text()) == original
        if name in ("target", "fullchain") and valid:
            rendered = json.loads(output.read_text())
            expected = copy.deepcopy(original)
            expected["apps"]["tls"]["certificates"]["load_files"].append(pair)
            expected["apps"]["http"]["servers"]["private"]["routes"].insert(0, {
                "match": [{"host": [CLOUD]}], "terminal": True,
                "handle": [{"handler": "reverse_proxy", "upstreams": [{"dial": "192.168.1.205:8080"}]}]})
            safe = safe and rendered == expected
            validation = subprocess.run([caddy, "validate", "--config", output], env=env,
                                        capture_output=True, timeout=15)
            safe = safe and validation.returncode == 0
        ok = safe and (valid if name in ("target", "fullchain") else result.returncode != 0 and not output.exists())
        print(f"{name}: return={result.returncode} output={output.exists()} {'PASS' if ok else 'FAIL'}")
        if not ok:
            failures.append(name)
    return int(bool(failures))


if __name__ == "__main__":
    binary = os.environ.get("CADDY") or shutil.which("caddy")
    if not binary:
        raise SystemExit("Set CADDY to a local Caddy executable")
    with TemporaryDirectory(prefix="r45-caddy-") as tmp:
        sys.exit(probe(Path(tmp), Path(sys.argv[1]).resolve(), binary))
