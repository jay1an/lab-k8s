#!/usr/bin/env python3
"""Install only the reviewed candidate UI assets/routes; default is read-only."""
import argparse
import fcntl
import grp
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from static_routes import add_static_routes

CURRENT = Path("/etc/lab-portal")
BASE = Path("/opt/lab-portal/releases/lab-candidate-a1-68d115ec-oidc-source-v1")
DEST = Path("/opt/lab-portal/releases/lab-candidate-nav-r12w4-fe22521")
UNIT = "lab-portal-gateway.service"
BUNDLE = Path(__file__).resolve().parent


def run(command):
    result = subprocess.run([str(x) for x in command], capture_output=True, text=True, timeout=45)
    with (BUNDLE / "host-commands.log").open("a") as stream:
        os.chmod(stream.name, 0o600)
        stream.write(json.dumps({"command": [str(x) for x in command], "exit": result.returncode,
                                 "stdout": result.stdout if command[0] != "curl" else "[response omitted]",
                                 "stderr": result.stderr}) + "\n")
    result.check_returncode()
    return result.stdout


def switch(target):
    with tempfile.TemporaryDirectory(prefix=".candidate-nav-switch-", dir=CURRENT.parent) as tmp:
        link = Path(tmp) / "link"
        link.symlink_to(target)
        link.replace(CURRENT)


def fetch(path):
    return run(["curl", "--noproxy", "*", "--silent", "--show-error", "--fail", "--max-time", "10",
                "--cacert", BUNDLE / "candidate-ca.crt", "https://coder-candidate.lab.internal" + path])


def record(value):
    path = BUNDLE / "host-executed.json"
    path.write_text(json.dumps(value, indent=2) + "\n")
    os.chmod(path, 0o600)
    os.chown(path, BUNDLE.stat().st_uid, BUNDLE.stat().st_gid)
    log = BUNDLE / "host-commands.log"
    if log.exists():
        os.chown(log, BUNDLE.stat().st_uid, BUNDLE.stat().st_gid)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--execute", action="store_true")
    mode.add_argument("--rollback", action="store_true")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("administrator terminal required; enter the password only in your terminal")
    current = CURRENT.resolve(strict=True)
    if current not in (BASE, DEST):
        raise SystemExit("gateway changed since review; retained unchanged")
    if args.rollback:
        if current == DEST:
            switch(BASE);run(["systemctl", "restart", UNIT]);run(["systemctl", "is-active", "--quiet", UNIT])
        record({"rolled_back": True, "release": str(BASE), "data_deleted": False})
        print("candidate UI routes rolled back; data and existing gateway routes retained")
        return
    original = json.loads((BASE / "caddy.json").read_text())
    mapping = json.loads((BUNDLE / "overlay-map.json").read_text())
    assets = BUNDLE / "site/assets"
    files = list(assets.iterdir())
    if len(files) != 884 or any(not f.is_file() or f.is_symlink() or f.name.endswith(".map") for f in files):
        raise SystemExit("static asset input changed; retained unchanged")
    if not all((assets / name).is_file() for name in mapping.values()):
        raise SystemExit("mapped entry asset missing")
    config = add_static_routes(original, mapping, DEST / "site")
    if not args.execute:
        print(json.dumps({"read_only": True, "asset_files": len(files), "additional_GET_HEAD_asset_routes": 3,
                          "api_websocket_and_identity_routes_unchanged": True, "restart_required": True}))
        return
    if current == DEST:
        assert json.loads((DEST / "caddy.json").read_text()) == config
        print("candidate static UI release already active")
        return
    # Check the fixed official entry URLs before making any host changes.
    html = fetch("/workspaces")
    assert all(old_path in html for old_path in mapping), "official entry changed; retained unchanged"
    gid = grp.getgrnam("lab-portal-gateway").gr_gid
    with Path("/run/lock/lab-candidate-a1.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert CURRENT.resolve(strict=True) == BASE
        if not DEST.exists():
            with tempfile.TemporaryDirectory(prefix=".candidate-nav-stage-", dir=BASE.parent) as tmp:
                staged = Path(tmp) / "gateway";staged.mkdir(mode=0o750);os.chown(staged, 0, gid)
                for child in BASE.iterdir():
                    if child.name != "caddy.json":
                        (staged / child.name).symlink_to(child)
                shutil.copytree(BUNDLE / "site", staged / "site")
                for path in [staged / "site", *(staged / "site").rglob("*")]:
                    os.chown(path, 0, gid);os.chmod(path, 0o750 if path.is_dir() else 0o640)
                path = staged / "caddy.json";path.write_text(json.dumps(config, indent=2) + "\n")
                os.chown(path, 0, gid);os.chmod(path, 0o640)
                staged.rename(DEST)
        assert not DEST.is_symlink() and DEST.stat().st_uid == 0
        assert json.loads((DEST / "caddy.json").read_text()) == config
        run([DEST / "caddy", "validate", "--config", DEST / "caddy.json"])
        try:
            switch(DEST);run(["systemctl", "restart", UNIT]);run(["systemctl", "is-active", "--quiet", UNIT])
            for old_path, name in mapping.items():
                assert fetch(old_path) == (assets / name).read_text()
            assert "2.38.7" in json.loads(fetch("/api/v2/buildinfo"))["version"]
        except BaseException:
            switch(BASE);run(["systemctl", "restart", UNIT]);raise
    record({"completed": True, "release": str(DEST), "previous": str(BASE), "static_files": len(files),
            "api_websocket_and_identity_routes_unchanged": True, "old_routes_preserved": True,
            "cluster_objects_changed": False, "data_deleted": False})
    print("candidate Coder UI assets active; original API, identity and WebSocket routes retained")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        raise SystemExit("candidate UI step failed; existing gateway retained or restored: " + str(error))
