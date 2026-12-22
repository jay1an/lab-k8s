import json, os, pathlib, subprocess, sys, tempfile, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import student_env as se
from test_student_env import FakeEnvironment

class TemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tf = (pathlib.Path(__file__).resolve().parents[1] / "integration/template-env.tf").read_text()
        assert 'element(split("@sha256:", local.effective_image), 1)' in cls.tf
        assert 'local.lab_env_image_digest' in cls.tf
        assert 'local.lab_env_current' in cls.tf
        assert 'local.home_path' in cls.tf
        assert 'var.workspace_image' not in cls.tf
    def evaluate(self, selected_image, workspace_id, home):
        digest_hex = selected_image.split("@sha256:", 1)[1]
        self.assertEqual(len(digest_hex), 64)
        image_digest = "sha256:" + digest_hex
        current = pathlib.Path(home) / ".lab-env/workspaces" / workspace_id / digest_hex / "current"
        return image_digest, current
    def test_no_directory_and_selected_catalog_images_both_ensure(self):
        home = pathlib.Path(tempfile.mkdtemp(prefix="template-env-"))
        base = home / "base"; base.mkdir(); (base / "basepkg.py").write_text("VALUE='base'")
        images = ["registry.example.invalid/lab/cpu@sha256:" + "a" * 64,
                  "registry.example.invalid/lab/gpu@sha256:" + "b" * 64]
        workspace = "00000000-0000-4000-8000-000000000009"
        for image in images:
            digest, current = self.evaluate(image, workspace, home)
            # no environment directory exists before ensure
            self.assertFalse(current.exists())
            env = FakeEnvironment(home, workspace, digest); env.base_site = base
            info = env.ensure()
            self.assertEqual(env.image_digest, digest)
            self.assertTrue(current.is_symlink()); self.assertEqual(current.resolve(), info.path)
            self.assertEqual(info.path.parent.name, digest[7:])
            self.assertTrue((current / "bin/python").exists())
            self.assertTrue((current / "bin/pip").exists())
        # Both full image references remain isolated and old digest/current retained.
        self.assertNotEqual(images[0], images[1])
        dirs = list((home / ".lab-env/workspaces" / workspace).iterdir())
        self.assertEqual(len([d for d in dirs if d.name in (images[0].split("sha256:")[1], images[1].split("sha256:")[1])]), 2)
    def test_personal_current_bin_is_not_used_as_base(self):
        base = pathlib.Path(tempfile.mkdtemp(prefix="template-base-")); (base / "basepkg.py").write_text("VALUE='base'")
        home = pathlib.Path(tempfile.mkdtemp(prefix="template-home-"))
        env = FakeEnvironment(home, "00000000-0000-4000-8000-000000000009", "sha256:" + "a" * 64); env.base_site = base; info = env.ensure()
        # Simulate a restart whose PATH puts the personal current/bin first.
        envp = os.environ.copy(); envp["PATH"] = str(info.path / "bin") + ":/usr/bin:/bin"
        code = ("import sys;sys.path.insert(0," + repr(str(pathlib.Path(__file__).resolve().parents[1])) + ");"
                "import student_env;print(student_env.find_base_python(" + repr(str(home)) + "))")
        chosen = subprocess.check_output([str(info.path / "bin/python"), "-c", code], env=envp, text=True).strip()
        self.assertNotIn(str(home / ".lab-env"), chosen)
        self.assertTrue(pathlib.Path(chosen).is_file())

if __name__ == "__main__": unittest.main()
