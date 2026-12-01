import importlib.util, json, pathlib, subprocess, sys, tempfile, unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("workspace_status", HERE / "workspace-status.py")
ws = importlib.util.module_from_spec(spec); spec.loader.exec_module(ws)


def cgroup(root, cpu_max="150000 100000", usage="usage_usec 1000000\n", mem_max="max"):
    root = pathlib.Path(root); root.mkdir(parents=True, exist_ok=True)
    (root/"cgroup.controllers").write_text("cpu memory\n")
    (root/"cpu.max").write_text(cpu_max+"\n")
    (root/"cpu.stat").write_text(usage)
    (root/"memory.current").write_text("1048576\n")
    (root/"memory.max").write_text(mem_max+"\n")
    (root/"memory.stat").write_text("file 524288\n")
    return root


class Tests(unittest.TestCase):
    def test_fractional_limit_and_two_sample_diff(self):
        root = cgroup(tempfile.mkdtemp())
        self.assertEqual(ws.parse_cpu_max(root)["cores"], 1.5)
        with mock.patch.object(ws, "cpu_usage_usec", side_effect=[1_000_000, 2_500_000]):
            doc = ws.sample(root, tempfile.mkdtemp(), 0, 0.5, "no-such-tool")
        self.assertEqual(doc["cpu"]["cores"], 1.5)
        self.assertEqual(doc["cpu"]["usage"]["vcpu"], 3.0)
        self.assertEqual(doc["cpu"]["usage"]["percent_of_limit"], 200.0)

    def test_counter_reset_is_unknown(self):
        root = cgroup(tempfile.mkdtemp())
        with mock.patch.object(ws, "cpu_usage_usec", side_effect=[5_000_000, 1_000_000]):
            doc = ws.sample(root, tempfile.mkdtemp(), 0, 0.5, "no-such-tool")
        self.assertEqual(doc["cpu"]["usage"]["status"], "unknown")
        self.assertIn("reset", doc["cpu"]["usage"]["reason"])

    def test_unlimited_memory(self):
        root = cgroup(tempfile.mkdtemp())
        self.assertEqual(ws.read_memory(root)["status"], "unlimited")
        self.assertIsNone(ws.read_memory(root)["limit_bytes"])

    def test_missing_home_unknown(self):
        self.assertEqual(ws.read_disk("/definitely/not/here")["status"], "unknown")

    def test_gpu_zero_none(self):
        self.assertEqual(ws.read_gpus(0, "no-such-tool")["status"], "none")

    def test_gpu_expected_but_tool_missing(self):
        result = ws.read_gpus(1, "no-such-tool")
        self.assertEqual(result["status"], "unavailable")

    def test_gpu_count_mismatch_and_extra(self):
        tool = pathlib.Path(tempfile.mkdtemp())/"fake-nvidia-smi"
        tool.write_text("#!/bin/sh\nprintf 'GPU-a, Model, 16384, 1024, 5\\nGPU-b, Model, 16384, 2048, 7\\n'\n")
        tool.chmod(0o755)
        result = ws.read_gpus(1, str(tool))
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["count"], 2)
        self.assertEqual([g["uuid"] for g in result["gpus"]], ["GPU-a", "GPU-b"])

    def test_cgroup_v1_unsupported_cli(self):
        root = pathlib.Path(tempfile.mkdtemp())  # no cgroup.controllers
        result = subprocess.run([sys.executable, str(HERE/"workspace-status.py"), "--cgroup-root", str(root),
                                 "--home", tempfile.mkdtemp(), "--interval", "0"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["cpu"]["status"], "unsupported")


if __name__ == "__main__":
    unittest.main()
