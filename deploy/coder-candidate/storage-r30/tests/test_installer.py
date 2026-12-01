#!/usr/bin/env python3
import json, os, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import install_observer as I

def write(path, data, mode=0o600):
    path.write_text(data)
    path.chmod(mode)

def fixture(root):
    bundle = root / "bundle"; src = bundle / "observer-source"
    for name in I.SOURCE_REQUIRED:
        path = src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# observer module\n")
    (bundle / "SOURCE_REF").write_text("a3e2994ce1bb3bd93322e39332673e72a1ccf299\n")
    cfg = root / "executor.json"
    write(cfg, json.dumps({"helper": "/opt/lab-storage/releases/current/quota-helper",
                           "device": "/dev/sda1",
                           "storage": {"mountpoint": "/data", "storage_root": "/data/lab-storage-platform"}}))
    inp = root / "private"; inp.mkdir(mode=0o700)
    write(inp / "registry-nfs.json", json.dumps({"version": 1, "users": {}}))
    write(inp / "registry-longhorn.json", json.dumps({"version": 1, "users": {}}))
    write(inp / "observer.env", "LAB_STORAGE_SEND_URL=http://10.0.0.1:8100/internal/v1/storage/home/observations\nLAB_STORAGE_ORIGIN=lab-storage-observer\n")
    write(inp / "policy-token", "not-a-real-token\n")
    write(inp / "longhorn-kubeconfig", "apiVersion: v1\n")
    return bundle, cfg, inp

def main():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td); bundle, cfg, inp = fixture(root); prefix = root / "root"
        executor = I.load_executor(cfg)
        plan = I.plan(bundle, inp, executor, prefix)
        assert "nfs.json" not in plan["inputs"] and plan["test_root"] is True
        first = I.install(bundle, inp, executor, prefix)
        code = pathlib.Path(first["code"]); assert (code / "SOURCE_REF").read_text().strip() == "a3e2994ce1bb3bd93322e39332673e72a1ccf299"
        unit = prefix / "etc/systemd/system/lab-storage-observer-nfs.service"
        assert unit.is_file() and "@CONFIG@" not in unit.read_text()
        second = I.install(bundle, inp, executor, prefix)
        assert code == pathlib.Path(second["code"])
        # A changed private file must fail without overwriting the installed one.
        original = (prefix / "etc/lab-storage-observer/registry-nfs.json").read_bytes()
        write(inp / "registry-nfs.json", json.dumps({"version": 1, "users": {"x": {}}}))
        try:
            I.install(bundle, inp, executor, prefix)
        except ValueError:
            pass
        else:
            raise AssertionError("changed config was overwritten")
        assert (prefix / "etc/lab-storage-observer/registry-nfs.json").read_bytes() == original
        # Missing source fails before any new code is switched.
        (bundle / "observer-source/services/lab-storage/lab_storage/observe.py").unlink()
        try:
            I.plan(bundle, inp, executor, prefix)
        except ValueError:
            pass
        else:
            raise AssertionError("missing source was accepted")
    print("observer installer OK: plan, idempotent code/units, config conflict and missing-source preserve")

if __name__ == "__main__":
    main()
