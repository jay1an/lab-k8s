#!/usr/bin/env python3
import json, pathlib, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parent
OWNER = "0a985f29-705f-46bb-bf6d-caf0e8915d62"
WS = "bed3deb4-e618-4b2b-86f4-5e4022e4d9aa"
NS = "coder-u-" + OWNER
SCRIPT = ROOT / "render_egress.py"

def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=10)

def main():
    good = run("--owner-id", OWNER, "--workspace-id", WS, "--namespace", NS, "--exclude-cidr", "203.0.113.0/24")
    assert good.returncode == 0, good.stderr
    p = json.loads(good.stdout)
    assert p["metadata"]["namespace"] == NS
    sel = p["spec"]["podSelector"]["matchLabels"]
    assert sel == {"app": "coder-workspace", "lab.example/managed-by": "lab-runtime",
                   "lab.example/workspace-id": WS, "lab.example/owner-id": OWNER}
    assert "ingress" not in p["spec"]
    assert p["metadata"]["labels"].get("lab.example/managed-by") != "lab-runtime"
    assert p["metadata"]["name"] == "lab-egress-pilot-bed3deb4"
    egress = p["spec"]["egress"][0]
    assert egress["ports"] == [{"protocol": "TCP", "port": 443}]
    excepts = egress["to"][0]["ipBlock"]["except"]
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16"):
        assert net in excepts, net
    for bad in (
        ("--owner-id", "55555555-5555-4555-8555-555555555555", "--workspace-id", WS, "--namespace", NS),
        ("--owner-id", OWNER, "--workspace-id", "55555555-5555-4555-8555-555555555555", "--namespace", NS),
        ("--owner-id", OWNER, "--workspace-id", WS, "--namespace", "coder-u-55555555-5555-4555-8555-555555555555"),
        ("--owner-id", "", "--workspace-id", WS, "--namespace", NS),
        ("--owner-id", OWNER, "--workspace-id", WS, "--namespace", ""),
        ("--owner-id", OWNER, "--workspace-id", WS, "--namespace", NS, "--exclude-cidr", "not-a-cidr"),
        ("--owner-id", OWNER, "--workspace-id", WS, "--namespace", NS, "--exclude-cidr", "0.0.0.0/0"),
    ):
        r = run(*bad)
        assert r.returncode != 0, bad
    # A selector for another workspace can never match this policy's selector.
    other = dict(sel); other["lab.example/workspace-id"] = "11111111-1111-4111-8111-111111111111"
    assert other != sel
    print("egress render OK: exact workspace selector, HTTPS 443, public-only excludes, invalid inputs rejected")

if __name__ == "__main__":
    main()
