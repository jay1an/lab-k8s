#!/usr/bin/env python3
"""Build a complete Caddy candidate adding only Nextcloud route + independent cloud certificate.

Default refuses unless the exact 192.168.1.205:443 service is unambiguous, the old sites are on
that service, and the real cloud-only certificate/key verify against the trusted CA store.
"""
import argparse, datetime, json, os, pathlib, re, subprocess, sys, tempfile

CLOUD = "cloud.lab.apple1ab.site"
EXISTING = ["coder.lab.apple1ab.site", "idp.lab.apple1ab.site", "*.apps.lab.apple1ab.site"]
ADDRESS = "192.168.1.205:443"
UPSTREAM = "192.168.1.205:8080"


def run(args, env=None):
    return subprocess.run(args, capture_output=True, text=True, check=False, env=env)


def all_hosts(node):
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "host" and isinstance(value, list):
                found.extend(x for x in value if isinstance(x, str))
            else:
                found.extend(all_hosts(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(all_hosts(value))
    return found


def cert_info(cert_path, key_path, ca_file=None):
    cert = pathlib.Path(cert_path); key = pathlib.Path(key_path)
    for path in (cert, key):
        if path.is_symlink() or not path.is_file():
            raise ValueError("certificate/key must be regular non-symlink files: " + str(path))
    pem_text = cert.read_text(errors="ignore")
    blocks = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", pem_text, re.S)
    if not blocks:
        raise ValueError("certificate is not PEM")
    leaf = blocks[0]
    intermediates = "\n".join(blocks[1:])
    if "PRIVATE KEY-----" not in key.read_text(errors="ignore"):
        raise ValueError("key is not PEM")
    meta = run(["openssl", "x509", "-in", str(cert), "-noout", "-enddate", "-ext", "subjectAltName"])
    if meta.returncode != 0:
        raise ValueError("OpenSSL cannot parse certificate")
    sans = re.findall(r"DNS:([^,\s]+)", meta.stdout)
    expiry = re.search(r"notAfter=(.+)", meta.stdout)
    if not expiry:
        raise ValueError("certificate has no expiry")
    if set(sans) != {CLOUD}:
        raise ValueError("certificate SAN must contain only " + CLOUD)
    try:
        expires = datetime.datetime.strptime(expiry.group(1).strip(), "%b %d %H:%M:%S %Y %Z").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        raise ValueError("invalid certificate expiry")
    if expires <= datetime.datetime.now(datetime.timezone.utc):
        raise ValueError("certificate is expired")
    ca = ca_file or os.environ.get("SSL_CERT_FILE") or "/etc/ssl/certs/ca-certificates.crt"
    if not pathlib.Path(ca).is_file():
        raise ValueError("trusted CA file not found")
    with tempfile.TemporaryDirectory() as directory:
        leaf_path = pathlib.Path(directory) / "leaf.pem"
        leaf_path.write_text(leaf + "\n")
        args = ["openssl", "verify", "-purpose", "sslserver", "-CAfile", ca]
        if intermediates.strip():
            chain_path = pathlib.Path(directory) / "intermediates.pem"
            chain_path.write_text(intermediates + "\n")
            args += ["-untrusted", str(chain_path)]
        args.append(str(leaf_path))
        verify = run(args)
        if verify.returncode != 0:
            raise ValueError("certificate chain is not trusted or incomplete: " + verify.stderr.strip()[:200])
    host = run(["openssl", "x509", "-in", str(cert), "-noout", "-checkhost", CLOUD])
    if host.returncode != 0 or "does match" not in host.stdout:
        raise ValueError("certificate does not match " + CLOUD)
    cert_pub = run(["openssl", "x509", "-in", str(cert), "-noout", "-pubkey"])
    key_pub = run(["openssl", "pkey", "-in", str(key), "-pubout"])
    if cert_pub.returncode != 0 or key_pub.returncode != 0 or cert_pub.stdout.strip() != key_pub.stdout.strip():
        raise ValueError("certificate and private key do not match")
    return {"subject_alt_names": sans, "not_after": expiry.group(1).strip(),
            "trusted": True, "chain_certificates": len(blocks)}


def cloud_route():
    return {"match": [{"host": [CLOUD]}],
            "handle": [{"handler": "reverse_proxy", "upstreams": [{"dial": UPSTREAM}]}],
            "terminal": True}


def plan(caddy, cert_path, key_path, ca_file=None):
    info = cert_info(cert_path, key_path, ca_file)
    servers = caddy.get("apps", {}).get("http", {}).get("servers", {})
    selected = [s for s in servers.values() if ADDRESS in (s.get("listen") or [])]
    if len(selected) != 1:
        raise ValueError("expected exactly one service listening on " + ADDRESS)
    server = selected[0]
    if CLOUD in all_hosts(server):
        raise ValueError("cloud host already present on the target service")
    present = set(all_hosts(server))
    for host in EXISTING:
        if host not in present:
            raise ValueError("existing host missing from target service: " + host)
    rendered = json.loads(json.dumps(caddy))
    rendered_server = rendered["apps"]["http"]["servers"][next(k for k, v in servers.items() if v is server)]
    rendered_server.setdefault("routes", []).insert(0, cloud_route())
    files = rendered.setdefault("apps", {}).setdefault("tls", {}).setdefault("certificates", {}).setdefault("load_files", [])
    entry = {"certificate": str(cert_path), "key": str(key_path)}
    if any(item.get("certificate") == str(cert_path) or item.get("key") == str(key_path) for item in files):
        raise ValueError("cloud certificate/key path already used by another entry")
    files.append(entry)
    return {"route": cloud_route(), "upstream": UPSTREAM, "certificate_added": True,
            "certificate": entry, "certificate_info": info, "existing_hosts_preserved": True,
            "rendered": rendered}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--caddy", required=True)
    parser.add_argument("--cloud-cert", required=True)
    parser.add_argument("--cloud-key", required=True)
    parser.add_argument("--ca-file")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        caddy_path = pathlib.Path(args.caddy)
        output = pathlib.Path(args.output)
        for path in (caddy_path, pathlib.Path(args.cloud_cert), pathlib.Path(args.cloud_key)):
            if output.resolve() == path.resolve():
                raise ValueError("output must not overwrite an input/certificate file")
        caddy = json.loads(caddy_path.read_text())
        result = plan(caddy, args.cloud_cert, args.cloud_key, args.ca_file)
        output.write_text(json.dumps(result["rendered"], indent=2) + "\n")
        summary = {k: result[k] for k in ("route", "upstream", "certificate_added", "certificate_info",
                                          "existing_hosts_preserved")}
        summary["candidate"] = str(output)
        summary["certificate"] = {"certificate": args.cloud_cert, "key": args.cloud_key}
        print(json.dumps(summary, indent=1))
        return 0
    except (OSError, ValueError) as error:
        print(json.dumps({"refused": str(error)}))
        return 2


if __name__ == "__main__":
    sys.exit(main())
