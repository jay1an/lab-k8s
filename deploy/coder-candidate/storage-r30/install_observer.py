#!/usr/bin/env python3
"""Plan/execute the private host observer install. Default is read-only plan.

Production paths are fixed under /opt/lab-storage-observer and
/etc/lab-storage-observer; nothing in the old /opt/lab-storage executor tree,
old units, credentials, registries, PVs or user files is modified.
"""
import argparse, json, os, pathlib, shutil, socket, subprocess, sys, urllib.parse

CODE_ROOT = pathlib.Path("/opt/lab-storage-observer")
CONFIG_ROOT = pathlib.Path("/etc/lab-storage-observer")
UNIT_ROOT = pathlib.Path("/etc/systemd/system")
EXECUTOR_DEFAULT = pathlib.Path("/etc/lab-storage/executor.json")
REQUIRED = ("registry-nfs.json", "registry-longhorn.json", "observer.env", "policy-token", "longhorn-kubeconfig")
SOURCE_REQUIRED = (
    "services/lab-storage/observe_once.py",
    "services/lab-storage/lab_storage/__init__.py",
    "services/lab-storage/lab_storage/observe.py",
    "services/lab-storage/lab_storage/model.py",
    "services/lab-storage/lab_storage/compat.py",
    "scripts/storage/storage.py",
    "scripts/storage/nfs_export.py",
)
ENV_KEYS = ("LAB_STORAGE_SEND_URL", "LAB_STORAGE_ORIGIN")

def refuse(msg):
    print(json.dumps({"decision": "REFUSED", "reason": msg}), file=sys.stderr)
    return 2

def load_executor(path):
    doc = json.loads(path.read_text())
    st = doc.get("storage") or {}
    helper, device, mount = doc.get("helper"), doc.get("device"), st.get("mountpoint")
    root = st.get("storage_root")
    kubectl = doc.get("kubectl", "/usr/local/bin/kubectl")
    for name, value in (("helper", helper), ("device", device), ("mount", mount), ("storage_root", root), ("kubectl", kubectl)):
        if not isinstance(value, str) or not value.startswith("/"):
            raise ValueError("executor config lacks absolute " + name)
    if not helper.endswith("/quota-helper") or device != "/dev/sda1" or mount != "/data":
        raise ValueError("executor helper/device/mount are outside the trusted R8 binding")
    return {"helper": helper, "device": device, "mount": mount, "kubectl": kubectl,
            "nfs_node": "lab-control-01", "nfs_root": root + "/users"}

def validate_inputs(input_dir, executor):
    files = {name: input_dir / name for name in REQUIRED}
    for name, path in files.items():
        if path.is_symlink() or not path.is_file():
            raise ValueError("private input missing/not regular: " + name)
        if os.stat(path).st_mode & 0o077:
            raise ValueError("private input must be mode 0600: " + name)
    env = {}
    for line in files["observer.env"].read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or key not in ENV_KEYS or not value:
            raise ValueError("observer.env has an unexpected key")
        env[key] = value
    if set(env) != set(ENV_KEYS):
        raise ValueError("observer.env must define both LAB_STORAGE_SEND_URL and LAB_STORAGE_ORIGIN")
    parsed = urllib.parse.urlsplit(env["LAB_STORAGE_SEND_URL"])
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("LAB_STORAGE_SEND_URL must be a credential-free internal URL")
    if parsed.path != "/internal/v1/storage/home/observations":
        raise ValueError("LAB_STORAGE_SEND_URL must target the W2 observations path")
    for name in ("registry-nfs.json", "registry-longhorn.json"):
        doc = json.loads(files[name].read_text())
        if doc.get("version") != 1 or not isinstance(doc.get("users"), dict):
            raise ValueError(name + " is not a version 1 registry")
    return files, env

def plan(bundle, input_dir, executor, test_root=None):
    source = bundle / "observer-source"
    missing = [name for name in SOURCE_REQUIRED if not (source / name).is_file()]
    if missing:
        raise ValueError("observer source is incomplete: " + ",".join(missing))
    files, env = validate_inputs(input_dir, executor)
    root = test_root or pathlib.Path("/")
    code = root / str(CODE_ROOT).lstrip("/") / "releases" / (bundle / "SOURCE_REF").read_text().strip()
    return {"source": str(source), "code": str(code), "config": str(root / str(CONFIG_ROOT).lstrip("/")),
            "units": [str(root / str(UNIT_ROOT).lstrip("/") / "lab-storage-observer-nfs.service"),
                      str(root / str(UNIT_ROOT).lstrip("/") / "lab-storage-observer-longhorn.service")],
            "inputs": {k: str(v) for k, v in files.items()}, "executor": executor, "env_keys": sorted(env),
            "test_root": bool(test_root)}

def _public_code_modes(root):
    for path in [root, *root.rglob("*")]:
        if path.is_symlink():
            continue
        os.chmod(path, 0o755 if path.is_dir() else 0o644)


def copy_tree(source, dest, source_ref):
    if dest.exists():
        current = (dest / "SOURCE_REF").read_text().strip() if (dest / "SOURCE_REF").is_file() else ""
        if current != source_ref:
            raise ValueError("code release already exists with a different source")
        _public_code_modes(dest)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    staging = dest.parent / (dest.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    shutil.copytree(source, staging, symlinks=True)
    _public_code_modes(staging)
    (staging / "SOURCE_REF").write_text(source_ref + "\n")
    os.chmod(staging, 0o755)
    staging.rename(dest)

def preflight(p):
    config_root = pathlib.Path(p["config"])
    for name, src in ((k, pathlib.Path(v)) for k, v in p["inputs"].items()):
        dst = config_root / name
        if dst.exists() and dst.read_bytes() != src.read_bytes():
            raise ValueError("existing private config differs; no switch: " + name)
    if not (pathlib.Path(__file__).resolve().parent / "units/lab-storage-observer-nfs.service.tmpl").is_file():
        raise ValueError("unit templates are missing")
    return True


def install(bundle, input_dir, executor, test_root=None):
    p = plan(bundle, input_dir, executor, test_root)
    preflight(p)
    if not p["test_root"] and os.geteuid() != 0:
        raise ValueError("run --execute with sudo on lab-control-01")
    if not p["test_root"] and socket.gethostname().split(".")[0] != "lab-control-01":
        raise ValueError("this installer is only for lab-control-01")
    source = bundle / "observer-source"
    code_root = pathlib.Path(p["code"]).parent.parent
    config_root = pathlib.Path(p["config"])
    unit_root = pathlib.Path(p["units"][0]).parent
    code_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True, mode=0o750)
    unit_root.mkdir(parents=True, exist_ok=True)
    source_ref = (bundle / "SOURCE_REF").read_text().strip()
    copy_tree(source, pathlib.Path(p["code"]), source_ref)
    for name, src in ((k, pathlib.Path(v)) for k, v in p["inputs"].items()):
        dst = config_root / name
        data = src.read_bytes()
        if dst.exists() and dst.read_bytes() != data:
            raise ValueError("existing private config differs; use a dedicated replacement step: " + name)
        dst.write_bytes(data)
        dst.chmod(0o600)
    nfs = dict(executor)
    (config_root / "nfs.json").write_text(json.dumps(nfs, indent=2) + "\n")
    (config_root / "nfs.json").chmod(0o600)
    for template, out in (("lab-storage-observer-nfs.service.tmpl", "lab-storage-observer-nfs.service"),
                          ("lab-storage-observer-longhorn.service.tmpl", "lab-storage-observer-longhorn.service")):
        text = (pathlib.Path(__file__).resolve().parent / "units" / template).read_text()
        text = text.replace("@CODE@", str(code_root))
        text = text.replace("@CONFIG@", str(config_root))
        text = text.replace("@HELPER@", executor["helper"]).replace("@DEVICE@", executor["device"])
        text = text.replace("@MOUNT@", executor["mount"]).replace("@KUBECTL@", executor["kubectl"])
        text = text.replace("@NFS_NODE@", executor["nfs_node"])
        text = text.replace("@NFS_ROOT@", executor["nfs_root"])
        unit = unit_root / out
        if unit.exists() and unit.read_text() != text:
            unit.write_text(text)
        elif not unit.exists():
            unit.write_text(text)
        unit.chmod(0o644)
    current = code_root / "current"
    tmp_link = code_root / ".current.new"
    if tmp_link.exists() or tmp_link.is_symlink():
        tmp_link.unlink()
    tmp_link.symlink_to(os.path.relpath(p["code"], code_root))
    tmp_link.replace(current)
    if p["test_root"]:
        return p
    subprocess.run(["systemctl", "daemon-reload"], check=True, timeout=30)
    for unit in ("lab-storage-observer-nfs.service", "lab-storage-observer-longhorn.service"):
        subprocess.run(["systemctl", "enable", unit], check=True, timeout=30)
        subprocess.run(["systemctl", "start", "--no-block", unit], check=True, timeout=30)
    return p

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", type=pathlib.Path, default=pathlib.Path("/home/jay1an/coder/development/target/prepare-storage-r30"))
    ap.add_argument("--input-dir", type=pathlib.Path, required=True)
    ap.add_argument("--executor-config", type=pathlib.Path, default=EXECUTOR_DEFAULT)
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--test-root", type=pathlib.Path, help="internal test prefix (requires LAB_STORAGE_INSTALL_TEST=1)")
    a = ap.parse_args()
    try:
        if a.test_root and os.environ.get("LAB_STORAGE_INSTALL_TEST") != "1":
            raise ValueError("test root is not enabled")
        executor = load_executor(a.executor_config)
        p = plan(a.bundle, a.input_dir, executor, a.test_root)
        if not a.execute:
            print(json.dumps({"decision": "PLAN", **p}, indent=2))
            return 0
        install(a.bundle, a.input_dir, executor, a.test_root)
        print(json.dumps({"decision": "INSTALLED", "code": p["code"], "test_root": bool(a.test_root),
                          "units_started_nonblocking": not bool(a.test_root)}))
        return 0
    except Exception as exc:
        return refuse(str(exc))

if __name__ == "__main__":
    sys.exit(main())
