import json, os, pathlib, subprocess, sys, tempfile, threading, time, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import student_env as se

class FakeEnvironment(se.StudentEnvironment):
    """Create a real interpreter-backed synthetic venv without requiring ensurepip."""
    base_site = None
    jupyter = False
    builds = 0
    fail = False
    slow = 0.0

    def _base_sites(self):
        return [str(self.base_site)] if self.base_site else []

    def _base_has_jupyter(self):
        return self.jupyter

    def _create_venv(self, path):
        self.builds += 1
        if self.slow: time.sleep(self.slow)
        if self.fail: raise se.EnvironmentError("simulated disk full/ENOSPC", True)
        (path / "bin").mkdir(parents=True)
        (path / "bin/python").symlink_to(sys.executable)
        (path / "pyvenv.cfg").write_text("home = %s\ninclude-system-site-packages = false\nversion = %s\n" % (pathlib.Path(sys.executable).parent, "%d.%d" % sys.version_info[:2]))
        site = path / "lib" / ("python%d.%d" % sys.version_info[:2]) / "site-packages"
        (site / "pip").mkdir(parents=True)
        (site / "pip/__init__.py").write_text("VERSION='test'\n")
        (site / "pip/__main__.py").write_text(
            "import sys,pathlib\n"
            "a=sys.argv[1:]\n"
            "if a and a[0]=='--version': print('pip 0.0.test from', sys.prefix)\n"
            "elif a and a[0]=='freeze': print('mpmath==1.4.1')\n"
            "elif a and a[0]=='install': pathlib.Path(__file__).parent.parent.joinpath('pip-args.txt').write_text(' '.join(a))\n"
            "else: raise SystemExit(2)\n")

def fixture_env(base_site=None):
    home = pathlib.Path(tempfile.mkdtemp(prefix="student-env-"))
    e = FakeEnvironment(home, "00000000-0000-4000-8000-000000000001", "sha256:" + "1" * 64)
    e.base_site = base_site
    e.builds = 0; e.fail = False; e.slow = 0.0
    return home, e

class Tests(unittest.TestCase):
    def test_two_workspaces_restart_reuse_and_base_change(self):
        base = pathlib.Path(tempfile.mkdtemp(prefix="base-")); (base / "basepkg.py").write_text("VALUE='base'")
        home, a = fixture_env(base); b = FakeEnvironment(home, "00000000-0000-4000-8000-000000000002", "sha256:" + "1" * 64); b.base_site = base
        ia = a.ensure(); ib = b.ensure()
        self.assertFalse(ia.reused); self.assertFalse(ib.reused)
        self.assertNotEqual(ia.path, ib.path)
        start = time.monotonic(); reused = a.ensure(); elapsed = time.monotonic() - start
        self.assertTrue(reused.reused)
        self.assertLess(elapsed, 2.0)
        self.assertEqual(a.builds, 1); self.assertEqual(b.builds, 1)
        self.assertEqual(a.workspace_id, "00000000-0000-4000-8000-000000000001")
        # restart reuse does not rebuild
        old = ia.path
        changed = FakeEnvironment(home, a.workspace_id, "sha256:" + "2" * 64); changed.base_site = base
        new = changed.ensure()
        self.assertNotEqual(new.path, old); self.assertTrue(old.is_dir())
        self.assertEqual(a.execute("import sys;print(sys.prefix)").stdout.strip(), str(old))
        self.assertEqual(a.execute("import basepkg;print(basepkg.VALUE)").stdout.strip(), "base")
    def test_personal_packages_precede_base_and_pip_identity(self):
        base = pathlib.Path(tempfile.mkdtemp(prefix="base-")); (base / "mpmath.py").write_text("VALUE='base'")
        (base / "torch.py").write_text("VALUE='base-torch'")
        home, e = fixture_env(base); info = e.ensure()
        site = e._site_packages(e.path); (site / "mpmath.py").write_text("VALUE='personal'")
        self.assertEqual(e.execute("import mpmath;print(mpmath.VALUE)").stdout.strip(), "personal")
        self.assertEqual(e.execute("import torch;print(torch.VALUE)").stdout.strip(), "base-torch")
        self.assertFalse((e.path / "torch.py").exists())  # base package referenced, not copied
        pip = e.execute("import pip,sys;assert sys.prefix==%r;print(pip.__file__)" % str(e.path))
        self.assertEqual(pip.returncode, 0); self.assertTrue(pip.stdout.strip().startswith(str(e.path)))
        # no kernel when the base lacks ipykernel
        self.assertFalse(info.jupyter)
        self.assertFalse((e.path / "share/jupyter/kernels/python3").exists())
        # shell export is safe to eval and activates children (including non-login shells)
        out = subprocess.check_output(["/bin/sh", "-ec", e.shell_export() + 'python -c "import sys;print(sys.prefix)"'], text=True)
        self.assertEqual(out.strip(), str(e.path))
        # a moved console entrypoint is repaired in place without rebuilding/losing packages
        pip = e.path / "bin/pip"; pip.rename(e.path / "bin/pip.old")
        self.assertTrue(e.ensure().reused)
        self.assertTrue(pip.is_file() and os.access(pip, os.X_OK))
        self.assertIn("mpmath", pathlib.Path(e.export_manifest()["requirements"]).read_text())
        self.assertTrue((e.path / "bin/pip.old").exists())
        self.assertIn("personal", e.execute("import mpmath;print(mpmath.VALUE)").stdout)
    def test_jupyter_kernel_and_actual_interpreter_execution(self):
        base = pathlib.Path(tempfile.mkdtemp(prefix="base-")); (base / "ipykernel.py").write_text("")
        home, e = fixture_env(base); e.jupyter = True; info = e.ensure()
        self.assertTrue(info.jupyter)
        spec = e.path / "share/jupyter/kernels" / info.manifest["kernel"] / "kernel.json"
        self.assertTrue(spec.is_file()); data = json.loads(spec.read_text())
        self.assertEqual(data["argv"][0], str(e.path / "bin/python"))
        self.assertTrue((e.path / "share/jupyter/kernels/python3").is_symlink())
        # Execute through the interpreter named by the kernel spec (local base has no Jupyter protocol package).
        out = subprocess.check_output([data["argv"][0], "-c", "import sys;print(sys.prefix)"], text=True)
        self.assertEqual(out.strip(), str(e.path))
        self.assertIn("python3", e.shell_export())
        self.assertIn("VIRTUAL_ENV", e.shell_export())
    def test_offline_wheels_export_rebuild_and_failure_retains_old(self):
        base = pathlib.Path(tempfile.mkdtemp(prefix="base-")); (base / "basepkg.py").write_text("VALUE='base'")
        home, e = fixture_env(base)
        info = e.ensure(); old = e.path
        wheelhouse = home / "wheelhouse"; wheelhouse.mkdir()
        e.install_wheels(wheelhouse, ["mpmath==1.4.1"])
        args = (e._site_packages(e.path) / "pip-args.txt").read_text()
        self.assertIn("--no-index", args); self.assertIn("--find-links", args); self.assertNotIn("--index-url", args)
        exported = e.export_manifest()
        self.assertTrue(pathlib.Path(exported["manifest"]).is_file())
        self.assertIn("mpmath==1.4.1", pathlib.Path(exported["requirements"]).read_text())
        rebuilt = e.rebuild_from_manifest(exported["manifest"], wheelhouse)
        self.assertTrue(e.path.is_dir()); self.assertTrue(any(old.parent.glob(old.name + ".previous-*")))
        self.assertIn("mpmath==1.4.1", (e._site_packages(e.path) / "pip-args.txt").read_text())
        # Build failure keeps the valid old directory as a quarantined environment, not deletion.
        current = e.path
        (current / "lab-env.json").unlink()
        e.fail = True
        with self.assertRaises(se.EnvironmentError): e.ensure()
        self.assertTrue(any(current.parent.glob(current.name + ".*")))
        self.assertTrue(e.fail)
    def test_concurrency_and_corruption_retain(self):
        base = pathlib.Path(tempfile.mkdtemp(prefix="base-")); (base / "basepkg.py").write_text("VALUE='base'")
        home, e = fixture_env(base); e.slow = 0.15
        results = []
        def run():
            results.append(e.ensure().path)
        ts = [threading.Thread(target=run) for _ in range(2)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(len(results), 2); self.assertEqual(len(set(results)), 1)
        self.assertEqual(e.builds, 1)
        old = e.path
        (old / "bin/python").unlink()
        e.slow = 0.0
        new = e.ensure()
        self.assertEqual(new.path, old); self.assertTrue(any(old.parent.glob(old.name + ".broken-*")))
    def test_validation_profile_settings_and_entrypoint(self):
        with self.assertRaises(se.EnvironmentError): se.validate_workspace_id("not-uuid")
        with self.assertRaises(se.EnvironmentError): se.validate_image_digest("sha256:ABC")
        with self.assertRaises(se.EnvironmentError): se.validate_pypi_url("http://host/simple/")
        with self.assertRaises(se.EnvironmentError): se.validate_pypi_url("https://user:pw@host/simple/")
        with self.assertRaises(se.EnvironmentError): se.validate_pypi_url("https://host/simple/\nmalicious")
        home = pathlib.Path(tempfile.mkdtemp(prefix="lab'quote-"))
        e = FakeEnvironment(home, "00000000-0000-4000-8000-000000000001", "sha256:" + "1" * 64); e.ensure()
        injected = home / "injected"
        script = e.shell_export() + "touch " + repr(str(injected))
        subprocess.run(["/bin/sh", "-ec", script], check=True)
        self.assertTrue(injected.exists())
        home = pathlib.Path(tempfile.mkdtemp(prefix="profile-")); profile = home / ".profile"; profile.write_text("existing=1\n")
        tool = pathlib.Path(se.__file__); se.install_profile(profile, tool); se.install_profile(profile, tool)
        text = profile.read_text(); self.assertTrue(text.startswith("existing=1")); self.assertEqual(text.count("# >>> lab student environment >>>"), 1)
        self.assertNotIn(str(home / "env"), text)  # dynamic marker, no hardcoded workspace env path
        settings = home / "settings.json"; settings.write_text(json.dumps({"editor.fontSize": 14, "python.defaultInterpreterPath": "/chosen/python"}))
        se.merge_vscode_settings(settings, "/new/python")
        data = json.loads(settings.read_text()); self.assertEqual(data["python.defaultInterpreterPath"], "/chosen/python"); self.assertEqual(data["editor.fontSize"], 14)
        settings2 = home / "settings2.json"; se.merge_vscode_settings(settings2, "/new/python")
        self.assertEqual(json.loads(settings2.read_text())["python.defaultInterpreterPath"], "/new/python")
    def test_cli_help_and_offline_identity(self):
        out = subprocess.run([sys.executable, se.__file__, "--help"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0); self.assertIn("ensure", out.stdout)
        home, e = fixture_env(); self.assertEqual(e.ensure().abi, "cpython%d.%d" % sys.version_info[:2])

if __name__ == "__main__":
    unittest.main()
