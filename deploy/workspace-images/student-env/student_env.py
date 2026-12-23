#!/usr/bin/env python3
"""Persistent per-workspace Python environments under a student's Home.

Environment identity is (workspace UUID, base image digest, Python ABI). Environments are
private directories with a base-package .pth (personal packages take precedence), a pip from
that environment, and an optional Jupyter kernel. The tool never edits a base image or runs
network operations while creating an environment. Existing/quarantined environments are
retained on every failure.
"""
from __future__ import annotations
import argparse, fcntl, hashlib, json, os, pathlib, re, shlex, shutil, subprocess, sys, tempfile, time, uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

HEX64 = re.compile(r"^[0-9a-f]{64}$")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
SCHEMA = 1
PIP_WHEEL = pathlib.Path("/usr/share/python-wheels/pip-25.1.1-py3-none-any.whl")
PINNED_BASES = frozenset({
    "sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737",
    "sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab",
    "sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed",
})

class EnvironmentError(RuntimeError):
    def __init__(self, message, retryable=True):
        super().__init__(message); self.retryable = retryable

def validate_workspace_id(value):
    if not isinstance(value, str) or not UUID_RE.fullmatch(value.lower()):
        raise EnvironmentError("LAB_ENV_WORKSPACE_ID must be a workspace UUID", False)
    return value.lower()

def validate_image_digest(value):
    if not isinstance(value, str) or not value.startswith("sha256:") or not HEX64.fullmatch(value[7:]):
        raise EnvironmentError("LAB_ENV_IMAGE_DIGEST must be sha256:<64 lowercase hex>", False)
    return value

def validate_pypi_url(value):
    if value is None or value == "": return None
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value):
        raise EnvironmentError("LAB_PYPI_URL must be a credential-free HTTPS /simple/ URL", False)
    try:
        parts = urlsplit(value); port = parts.port
    except ValueError:
        raise EnvironmentError("LAB_PYPI_URL has an invalid port", False)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None or
            parts.path.rstrip("/") != "/simple" or parts.query or parts.fragment or port == 0 or (port is not None and port > 65535)):
        raise EnvironmentError("LAB_PYPI_URL must be a credential-free HTTPS /simple/ URL with a valid host/port", False)
    return value

@dataclass
class EnvironmentInfo:
    workspace_id: str
    image_digest: str
    abi: str
    path: pathlib.Path
    reused: bool
    jupyter: bool
    manifest: dict

def find_base_python(home):
    """Prefer the image interpreter behind a venv, never a personal env interpreter."""
    home = pathlib.Path(home)
    candidates = []
    base = getattr(sys, "_base_executable", None)
    if base: candidates.append(base)
    base_prefix = getattr(sys, "base_prefix", sys.prefix)
    for name in ("python3", "python"):
        p = pathlib.Path(base_prefix) / "bin" / name
        if p.is_file(): candidates.append(str(p))
    for candidate in candidates:
        try:
            cp = pathlib.Path(candidate).resolve()
            if cp.is_file() and not (home / ".lab-env") in cp.parents and cp != home / ".lab-env":
                return str(candidate)
        except Exception:
            continue
    return sys.executable

class StudentEnvironment:
    def __init__(self, home, workspace_id, image_digest, base_python=None, pypi_url=None, root=None):
        self.home = pathlib.Path(home)
        self.workspace_id = validate_workspace_id(workspace_id)
        self.image_digest = validate_image_digest(image_digest)
        self.base_python = str(base_python or find_base_python(self.home))
        self.pypi_url = validate_pypi_url(pypi_url)
        self.root = pathlib.Path(root) if root else self.home / ".lab-env"
        self.abi = self._detect_abi()
        self.path = self.root / "workspaces" / self.workspace_id / self.image_digest[7:] / self.abi
        self.manifest_path = self.path / "lab-env.json"

    def _detect_abi(self):
        try:
            out = subprocess.check_output([self.base_python, "-c",
                "import sys;print(sys.implementation.name + str(sys.version_info.major) + '.' + str(sys.version_info.minor))"],
                text=True, timeout=15, env=self._offline_env())
            abi = out.strip()
            if not re.fullmatch(r"[a-z]+[0-9]+\.[0-9]+", abi):
                raise EnvironmentError("unsupported Python ABI", False)
            return abi
        except EnvironmentError:
            raise
        except Exception as exc:
            raise EnvironmentError("cannot inspect base Python: " + str(exc), True)

    def _offline_env(self):
        env = os.environ.copy()
        env.update({"PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONNOUSERSITE": "1",
                    "PIP_NO_CACHE_DIR": "1", "PIP_CONFIG_FILE": os.devnull})
        return env

    def _lock_path(self):
        return self.root / "locks" / (self.workspace_id + "-" + self.image_digest[7:] + "-" + self.abi + ".lock")

    def _point_current(self):
        """A stable per workspace/digest pointer; old ABI env dirs are retained."""
        parent = self.path.parent
        link = parent / "current"
        tmp = parent / (".current-" + uuid.uuid4().hex)
        try:
            tmp.symlink_to(self.abi)
            os.replace(tmp, link)
        finally:
            if tmp.is_symlink() or tmp.exists():
                try: tmp.unlink()
                except FileNotFoundError: pass

    def _quarantine(self, path, label="broken"):
        target = path.with_name(path.name + "." + label + "-" + time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8])
        os.replace(path, target)
        return target

    def _base_sites(self):
        code = "import site,json;print(json.dumps(site.getsitepackages()))"
        try:
            raw = subprocess.check_output([self.base_python, "-c", code], text=True, timeout=15, env=self._offline_env())
            sites = json.loads(raw)
        except Exception as exc:
            raise EnvironmentError("cannot inspect base site-packages: " + str(exc), True)
        import sysconfig
        candidate = pathlib.Path("/opt/jupyterlab/lib") / ("python%d.%d" % sys.version_info[:2]) / "site-packages"
        if candidate.is_dir(): sites.append(str(candidate))
        return [str(p) for p in sites if str(p) and pathlib.Path(p).is_dir()]

    def _base_has_jupyter(self):
        candidates = [self.base_python]
        jupyter_python = pathlib.Path("/opt/jupyterlab/bin/python")
        if jupyter_python.is_file(): candidates.append(str(jupyter_python))
        for python in candidates:
            try:
                if subprocess.run([python, "-c", "import importlib.util,sys;sys.exit(0 if importlib.util.find_spec('ipykernel') else 1)"],
                                  env=self._offline_env(), timeout=15).returncode == 0:
                    return True
            except Exception:
                continue
        return False

    def _create_venv(self, path):
        # These three read-only images ship the same pip wheel as ensurepip. Avoid
        # compiling hundreds of .pyc files over RWX during the first launch.
        seed = (self.image_digest in PINNED_BASES and self.abi == "cpython3.13"
                and PIP_WHEEL.is_file() and not PIP_WHEEL.is_symlink())
        cmd = [self.base_python, "-I", "-m", "venv"]
        if seed:
            cmd.append("--without-pip")
        result = subprocess.run([*cmd, str(path)], env=self._offline_env(),
                                capture_output=True, text=True, timeout=180)
        if result.returncode != 0:
            raise EnvironmentError("venv creation failed: " + (result.stderr or result.stdout)[-300:], True)
        if seed:
            # Launch the wheel inside the empty venv, with no system pip, config
            # or package index. Keep the regular, independently upgradable pip.
            script = """
import os, runpy, sys
path, wheel = sys.argv[1:]
if sys.prefix == sys.base_prefix or not os.path.samefile(sys.prefix, path):
    raise SystemExit("unexpected venv")
sys.path.insert(0, wheel)
sys.argv = ["pip", "install", "--no-index", "--no-deps", "--no-compile",
            "--ignore-installed", "--no-cache-dir", "--disable-pip-version-check", wheel]
runpy.run_module("pip", run_name="__main__", alter_sys=True)
"""
            result = subprocess.run([str(path / "bin/python"), "-IB", "-c", script, str(path), str(PIP_WHEEL)],
                                    env={**{k: v for k, v in os.environ.items() if not k.startswith("PIP_")},
                                         "PIP_CONFIG_FILE": os.devnull},
                                    capture_output=True, text=True, timeout=180)
            if result.returncode != 0:
                raise EnvironmentError("offline pip installation failed: " + (result.stderr or result.stdout)[-300:], True)

    def _pip_version(self, path):
        result = subprocess.run([str(path / "bin/python"), "-m", "pip", "--version"], env=self._offline_env(),
                                capture_output=True, text=True, timeout=60)
        return (result.returncode == 0 and result.stdout.strip().startswith("pip ") and
                str(path) in result.stdout)

    def _ensure_pip(self, path):
        if self._repair_pip_entry(path):
            return
        ensure = subprocess.run([str(path / "bin/python"), "-m", "ensurepip", "--upgrade"], env=self._offline_env(),
                                capture_output=True, text=True, timeout=180)
        if ensure.returncode != 0 or not self._repair_pip_entry(path):
            raise EnvironmentError("environment has no pip/ensurepip; refusing system pip fallback", True)

    def _repair_pip_entry(self, path):
        """Restore only the environment's console entrypoints from its working python -m pip.

        Existing packages/site-packages are untouched. A moved/broken console script is retained
        as *.broken-* before installing a wrapper that execs this environment's Python.
        """
        if not self._pip_version(path):
            return False
        for name in ("pip", "pip3"):
            entry = path / "bin" / name
            ok = False
            if entry.is_file() and os.access(entry, os.X_OK):
                probe = subprocess.run([str(entry), "--version"], env=self._offline_env(), capture_output=True, text=True, timeout=60)
                ok = (probe.returncode == 0 and probe.stdout.strip().startswith("pip ") and str(path) in probe.stdout)
            if ok:
                continue
            if entry.exists() or entry.is_symlink():
                try: entry.rename(entry.with_name(name + ".broken-" + time.strftime("%Y%m%dT%H%M%S")))
                except OSError: pass
            tmp = entry.with_name("." + name + ".tmp-" + uuid.uuid4().hex)
            tmp.write_text("#!/bin/sh\nexec \"$(dirname \"$0\")/python\" -m pip \"$@\"\n")
            os.chmod(tmp, 0o755); os.replace(tmp, entry)
        return True

    def _site_packages(self, path):
        candidates = sorted((path / "lib").glob("python*/site-packages"))
        if not candidates:
            raise EnvironmentError("environment site-packages missing", True)
        return candidates[0]

    def _add_base_paths(self, path):
        sites = self._base_sites()
        site = self._site_packages(path)
        pth = site / "lab-base.pth"
        lines = [s for s in sites if s != str(site)]
        pth.write_text("\n".join(lines) + ("\n" if lines else ""))
        # Keep the base read-only; only the new environment's .pth references it.

    def _install_kernel(self, path, jupyter):
        if not jupyter: return None
        site = self._site_packages(path); kernel_name = "lab-env-" + self.workspace_id[:8] + "-" + self.image_digest[7:15] + "-" + self.abi.replace(".", "_")
        spec = {"argv": [str(path / "bin/python"), "-m", "ipykernel_launcher", "-f", "{connection_file}"],
                "display_name": "Python (workspace " + self.workspace_id[:8] + ")",
                "language": "python", "env": {"PYTHONNOUSERSITE": "1"}}
        kdir = path / "share/jupyter/kernels" / kernel_name; kdir.mkdir(parents=True, mode=0o700)
        (kdir / "kernel.json").write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n")
        # A python3 alias in the per-environment JUPYTER_PATH makes new notebooks prefer it.
        alias = path / "share/jupyter/kernels/python3"
        if not alias.exists():
            alias.symlink_to(kernel_name)
        return kernel_name

    def _write_manifest(self, path, jupyter, kernel_name):
        manifest = {"schema": SCHEMA, "workspace_id": self.workspace_id, "image_digest": self.image_digest,
                    "abi": self.abi, "python": str(path / "bin/python"), "base_python": self.base_python,
                    "jupyter": bool(jupyter), "kernel": kernel_name, "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        tmp = path / ".lab-env.json.tmp"
        tmp.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True) + "\n")
        os.replace(tmp, self.manifest_path)

    def _valid(self):
        if not self.path.is_dir() or self.path.is_symlink(): return False
        try:
            manifest = json.loads(self.manifest_path.read_text())
            if manifest.get("schema") != SCHEMA or manifest.get("workspace_id") != self.workspace_id or manifest.get("image_digest") != self.image_digest or manifest.get("abi") != self.abi:
                return False
            if not (self.path / "bin/python").is_file() or not (self.path / "bin/python").is_symlink():
                # copied Python is also acceptable, but must exist and be executable
                if not os.access(self.path / "bin/python", os.X_OK): return False
            probe = subprocess.run([str(self.path / "bin/python"), "-c", "import sys;assert sys.prefix==sys.argv[1]", str(self.path)],
                                   env=self._offline_env(), capture_output=True, timeout=30)
            if probe.returncode != 0: return False
            if not self._repair_pip_entry(self.path): return False
            if manifest.get("jupyter") and not (self.path / "share/jupyter/kernels" / manifest.get("kernel", "missing") / "kernel.json").is_file():
                return False
            return True
        except Exception:
            return False

    def ensure(self):
        self.root.mkdir(parents=True, mode=0o700, exist_ok=True)
        self._lock_path().parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with open(self._lock_path(), "a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                if self._valid():
                    manifest = json.loads(self.manifest_path.read_text())
                    self._point_current()
                    return EnvironmentInfo(self.workspace_id, self.image_digest, self.abi, self.path, True, manifest.get("jupyter", False), manifest)
                if self.path.exists() or self.path.is_symlink():
                    self._quarantine(self.path, "broken")
                self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                try:
                    self._create_venv(self.path)
                    self._ensure_pip(self.path)
                    self._add_base_paths(self.path)
                    jupyter = self._base_has_jupyter()
                    kernel = self._install_kernel(self.path, jupyter)
                    self._write_manifest(self.path, jupyter, kernel)
                    manifest = json.loads(self.manifest_path.read_text())
                    self._point_current()
                    return EnvironmentInfo(self.workspace_id, self.image_digest, self.abi, self.path, False, jupyter, manifest)
                except EnvironmentError as exc:
                    if self.path.exists():
                        self._quarantine(self.path, "failed")
                    raise
                except Exception as exc:
                    if self.path.exists():
                        self._quarantine(self.path, "failed")
                    raise EnvironmentError("environment creation failed: " + str(exc)[:300], True)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

    def shell_export(self, env=None):
        env = env or self.path
        lines = ["export VIRTUAL_ENV=" + shlex.quote(str(env)),
                 "export PATH=" + shlex.quote(str(env / "bin")) + ":$PATH",
                 "export JUPYTER_PATH=" + shlex.quote(str(env / "share/jupyter"))]
        if self.pypi_url:
            lines.append("export PIP_INDEX_URL=" + shlex.quote(self.pypi_url))
        return "\n".join(lines) + "\n"

    def execute(self, code):
        return subprocess.run([str(self.path / "bin/python"), "-c", code], env=self._offline_env(),
                              capture_output=True, text=True, timeout=60)

    def export_manifest(self, out_dir=None):
        env = self.path
        if not self._valid(): raise EnvironmentError("environment is not valid; refusing export", True)
        out = pathlib.Path(out_dir) if out_dir else self.root / "exports" / self.workspace_id / self.image_digest[7:] / self.abi
        out.mkdir(parents=True, mode=0o700, exist_ok=True)
        site = self._site_packages(env)
        freeze = subprocess.run([str(env / "bin/python"), "-m", "pip", "freeze", "--path", str(site)],
                                env=self._offline_env(), capture_output=True, text=True, timeout=120)
        if freeze.returncode != 0: raise EnvironmentError("pip freeze failed: " + freeze.stderr[-300:], True)
        req = out / "requirements.txt"; tmp = out / ".requirements.tmp"
        tmp.write_text(freeze.stdout); os.replace(tmp, req)
        manifest = {"schema": SCHEMA, "workspace_id": self.workspace_id, "image_digest": self.image_digest,
                    "abi": self.abi, "base_python": self.base_python, "requirements": freeze.stdout,
                    "environment": str(env)}
        mf = out / "manifest.json"; temp = out / ".manifest.tmp"
        temp.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=1) + "\n"); os.replace(temp, mf)
        return {"manifest": str(mf), "requirements": str(req), "packages": len(freeze.stdout.splitlines())}

    def install_wheels(self, wheelhouse, packages=None):
        wheelhouse = pathlib.Path(wheelhouse)
        if not wheelhouse.is_dir(): raise EnvironmentError("offline wheelhouse directory missing", True)
        if not self._valid(): raise EnvironmentError("environment is not valid", True)
        if not self._pip_version(self.path): raise EnvironmentError("environment pip missing; refusing system pip", True)
        args = [str(self.path / "bin/python"), "-m", "pip", "install", "--no-index", "--no-cache-dir",
                "--find-links", str(wheelhouse)] + (list(packages) if packages else [str(p) for p in sorted(wheelhouse.glob("*.whl"))])
        result = subprocess.run(args, env=self._offline_env(), capture_output=True, text=True, timeout=300)
        if result.returncode != 0: raise EnvironmentError("offline wheel install failed: " + (result.stderr or result.stdout)[-300:], True)
        return result.stdout

    def rebuild_from_manifest(self, manifest_path, wheelhouse):
        data = json.loads(pathlib.Path(manifest_path).read_text())
        if data.get("workspace_id") != self.workspace_id or data.get("image_digest") != self.image_digest or data.get("abi") != self.abi:
            raise EnvironmentError("manifest identity/base/ABI differs; refusing rebuild", False)
        packages = [line.strip() for line in data.get("requirements", "").splitlines() if line.strip() and not line.startswith("#")]
        if self.path.exists():
            self._quarantine(self.path, "previous")
        info = self.ensure()
        if packages:
            self.install_wheels(wheelhouse, packages)
            # write a new manifest after the rebuild
            self._write_manifest(self.path, info.jupyter, info.manifest.get("kernel"))
        return info

def merge_vscode_settings(path, interpreter):
    path = pathlib.Path(path)
    data = {}
    if path.exists():
        try: data = json.loads(path.read_text())
        except Exception: raise EnvironmentError("existing VS Code settings are not valid JSON; refusing to overwrite", False)
    if not isinstance(data, dict): raise EnvironmentError("existing VS Code settings are not an object", False)
    # Preserve an explicit interpreter selection; only fill an absent default.
    data.setdefault("python.defaultInterpreterPath", str(interpreter))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n"); os.replace(tmp, path)
    return data

def install_profile(profile, tool_python, workspace_env="LAB_ENV_WORKSPACE_ID"):
    profile = pathlib.Path(profile)
    if profile.is_symlink(): raise EnvironmentError("refusing symlink profile", False)
    marker = "# >>> lab student environment >>>"
    block = (marker + "\n"
             "if [ -n \"${LAB_ENV_WORKSPACE_ID:-}\" ] && [ -n \"${LAB_ENV_IMAGE_DIGEST:-}\" ]; then\n"
             "  if [ -f " + shlex.quote(str(tool_python)) + " ]; then eval \"$(python3 " + shlex.quote(str(tool_python)) + " shell 2>/dev/null)\"; fi\n"
             "fi\n# <<< lab student environment <<<\n")
    lock = pathlib.Path(str(profile) + ".lab-env.lock")
    with open(lock, "a+") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        data = profile.read_text() if profile.exists() else ""
        if marker not in data:
            profile.parent.mkdir(parents=True, exist_ok=True)
            with open(profile, "a") as out:
                if data and not data.endswith("\n"): out.write("\n")
                out.write(block)
        fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    return profile

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["ensure", "shell", "export", "rebuild", "install-wheels", "profile", "vscode-settings"])
    p.add_argument("--home", default=os.environ.get("HOME", ""))
    p.add_argument("--workspace-id", default=os.environ.get("LAB_ENV_WORKSPACE_ID", ""))
    p.add_argument("--image-digest", default=os.environ.get("LAB_ENV_IMAGE_DIGEST", ""))
    p.add_argument("--pypi-url", default=os.environ.get("LAB_PYPI_URL", ""))
    p.add_argument("--out")
    p.add_argument("--manifest")
    p.add_argument("--wheelhouse")
    p.add_argument("--profile")
    p.add_argument("--tool-python")
    p.add_argument("--vscode-settings")
    a = p.parse_args(argv)
    try:
        if a.command == "profile":
            if not a.profile: raise EnvironmentError("--profile required", False)
            tool = a.tool_python or str(pathlib.Path(__file__).resolve())
            install_profile(a.profile, tool); return 0
        if a.command == "vscode-settings":
            merge_vscode_settings(a.vscode_settings, a.tool_python or sys.executable); return 0
        mgr = StudentEnvironment(a.home, a.workspace_id, a.image_digest, pypi_url=a.pypi_url)
        if a.command == "shell":
            print(mgr.shell_export()); return 0
        if a.command == "ensure":
            info = mgr.ensure(); print(json.dumps({"path": str(info.path), "reused": info.reused, "jupyter": info.jupyter, "abi": info.abi, "workspace_id": info.workspace_id}, ensure_ascii=False)); return 0
        if a.command == "export":
            print(json.dumps(mgr.export_manifest(a.out), ensure_ascii=False)); return 0
        if a.command == "rebuild":
            info = mgr.rebuild_from_manifest(a.manifest, a.wheelhouse); print(json.dumps({"path": str(info.path), "jupyter": info.jupyter})); return 0
        if a.command == "install-wheels":
            print(mgr.install_wheels(a.wheelhouse, None)); return 0
    except EnvironmentError as exc:
        print(json.dumps({"error": str(exc), "retryable": getattr(exc, "retryable", True)}, ensure_ascii=False), file=sys.stderr); return 2
    return 2
if __name__ == "__main__": sys.exit(main())
