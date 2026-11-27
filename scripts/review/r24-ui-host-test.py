#!/usr/bin/env python3
"""Focused R24 gateway tests; no host services or cluster writes."""
import copy
from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "target/prepare-ui-r24/tools"
sys.path.insert(0, str(TOOLS))
from routes_r24 import upgrade_routes
from static_routes import add_static_routes

spec = importlib.util.spec_from_file_location("r24_host", TOOLS / "host_step.py")
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)

MAPPING = {"/assets/index-qvI9HJFv.js": "index-new.js",
           "/assets/index-9dyBvm7O.css": "index-new.css"}


def fixture():
    base = {"apps": {"http": {"servers": {"private": {"routes": [
        {"@id": "oidc-source-acl", "match": [{"path": ["/realms/*"]}],
         "handle": [{"handler": "reverse_proxy", "upstreams": [{"dial": "idp:8080"}]}]},
        {"@id": "portal", "match": [{"path": ["/lab/*"]}], "terminal": True},
        {"match": [{"host": ["coder-candidate.lab.internal"],
                    "remote_ip": {"ranges": ["192.168.1.0/24"]}}],
         "handle": [{"handler": "reverse_proxy", "upstreams": [{"dial": "coder:3000"}]}]}
    ]}}}, "tls": {"certificates": {"load_files": [{"certificate": "/protected/cert.pem",
                                                       "key": "/protected/key.pem"}]}}}}
    return base, add_static_routes(base, MAPPING, "/old/site")


class Routes(unittest.TestCase):
    def test_only_assets_change(self):
        base, old = fixture()
        saved = copy.deepcopy(old)
        new = upgrade_routes(old, MAPPING, "/new/site")
        routes = new["apps"]["http"]["servers"]["private"]["routes"]
        routes[:] = [r for r in routes if not r.get("@id", "").startswith("lab-coder-nav-")]
        self.assertEqual(new, base)
        self.assertEqual(old, saved)

    def test_methods_and_client_acl_remain(self):
        _, old = fixture()
        new = upgrade_routes(old, MAPPING, "/new/site")
        added = [r for r in new["apps"]["http"]["servers"]["private"]["routes"]
                 if r.get("@id", "").startswith("lab-coder-nav-")]
        self.assertEqual(len(added), 3)
        for route in added:
            match = route["match"][0]
            self.assertEqual(match["method"], ["GET", "HEAD"])
            self.assertEqual(match["remote_ip"], {"ranges": ["192.168.1.0/24"]})
        self.assertEqual({r["match"][0]["path"][0] for r in added}, {*MAPPING, "/assets/*"})

    def test_changed_overlay_refused(self):
        _, old = fixture()
        old["apps"]["http"]["servers"]["private"]["routes"].pop(2)
        with self.assertRaises(ValueError):
            upgrade_routes(old, MAPPING, "/new/site")

    def test_prepared_assets(self):
        mapping, _, files = host.asset_inputs(TOOLS.parent)
        self.assertEqual(set(mapping), set(MAPPING))
        self.assertTrue(files)
        self.assertFalse(any(p.suffix == ".map" for p in files))


class Switch(unittest.TestCase):
    def exercise(self, fail=None):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            previous, dest, current = root / "previous", root / "new", root / "current"
            previous.mkdir()
            dest.mkdir()
            (previous / "caddy.json").write_text(json.dumps(fixture()[1]))
            current.symlink_to(previous)
            real_path = Path

            def paths(value):
                return root / "lock" if str(value) == "/run/lock/lab-candidate-a1.lock" else real_path(value)

            def public(*_):
                if fail:
                    raise fail

            with patch.multiple(host, CURRENT=current, PREVIOUS=previous, DEST=dest), \
                 patch.object(host, "Path", side_effect=paths), \
                 patch.object(host.os, "geteuid", return_value=0), \
                 patch.object(host.signal, "signal"), \
                 patch.object(host, "inspect"), \
                 patch.object(host, "asset_inputs", return_value=(MAPPING, root, [])), \
                 patch.object(host, "stage"), \
                 patch.object(host, "command", return_value="") as command, \
                 patch.object(host, "public_check", side_effect=public), \
                 patch.object(host, "record") as record, \
                 patch.object(sys, "argv", ["host_step", "--bundle", str(root), "--execute"]), \
                 redirect_stdout(io.StringIO()):
                if fail:
                    with self.assertRaises(type(fail)):
                        host.main()
                    self.assertEqual(current.resolve(), previous)
                    record.assert_not_called()
                else:
                    self.assertEqual(host.main(), 0)
                    self.assertEqual(current.resolve(), dest)
                    record.assert_called_once()
                restarts = [c for c in command.call_args_list if c.args[0][:2] == ["systemctl", "restart"]]
                self.assertEqual(len(restarts), 2 if fail else 1)

    def test_success_switch(self):
        self.exercise()

    def test_failed_public_check_restores_entry(self):
        self.exercise(ValueError("test public mismatch"))

    def test_interruption_restores_entry(self):
        self.exercise(InterruptedError("test interruption"))


if __name__ == "__main__":
    unittest.main()
