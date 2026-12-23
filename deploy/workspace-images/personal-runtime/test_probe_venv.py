"""Check the embedded interpreter probe without requiring system ensurepip."""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import PROBE_SCRIPT


class ProbeVenvTest(unittest.TestCase):
    def check_probe(self, origin, wrapper=True):
        code = PROBE_SCRIPT.split("<<'R57_VENV'\n", 1)[1].split("\nR57_VENV\n", 1)[0]
        folders = []

        def run(argv, **kwargs):
            self.assertEqual(kwargs["env"]["PIP_NO_INDEX"], "1")
            self.assertEqual(kwargs["env"]["PIP_CONFIG_FILE"], "/dev/null")
            if argv[2] == "venv":
                self.assertEqual(argv[0], "/image/python3")
                folder = Path(argv[3])
                folders.append(folder)
                self.assertEqual(folder.parent, Path("/tmp"))
                (folder / "bin").mkdir()
                if wrapper:
                    (folder / "bin/pip").touch()
                return subprocess.CompletedProcess(argv, 0)
            self.assertEqual(argv, [folders[0] / "bin/python", "-m", "pip", "--version"])
            installed = folders[0] if origin == "student" else "/opt/jupyterlab"
            return subprocess.CompletedProcess(argv, 0, stdout=f"pip 24 from {installed}/lib/pip (python 3.13)")

        output = StringIO()
        with (patch.object(subprocess, "run", side_effect=run), redirect_stdout(output),
             patch.object(sys, "_base_executable", "/image/python3", create=True)):
            exec(compile(code, "probe-venv", "exec"), {})
        self.assertFalse(folders[0].exists())
        return output.getvalue().strip()

    def test_student_environment_has_its_own_pip(self):
        self.assertEqual(self.check_probe("student"), "pip")

    def test_parent_pip_or_missing_entry_point_is_not_accepted(self):
        self.assertEqual(self.check_probe("parent"), "venv")
        self.assertEqual(self.check_probe("student", wrapper=False), "venv")

    def test_shell_syntax(self):
        subprocess.run(["/bin/sh", "-n"], input=PROBE_SCRIPT, text=True, check=True)


if __name__ == "__main__":
    unittest.main()
