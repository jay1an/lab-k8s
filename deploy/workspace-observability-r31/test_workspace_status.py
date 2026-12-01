import importlib.util, json, pathlib, subprocess, sys, tempfile, time, unittest
from unittest import mock
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("workspace_status", HERE/"workspace-status.py")
ws=importlib.util.module_from_spec(spec); spec.loader.exec_module(ws)

def cgroup(cpu_max="150000 100000", usage="usage_usec 1000000\n", mem_max="max"):
    root=pathlib.Path(tempfile.mkdtemp()); (root/"cgroup.controllers").write_text("cpu memory\n")
    (root/"cpu.max").write_text(cpu_max+"\n"); (root/"cpu.stat").write_text(usage)
    (root/"memory.current").write_text("1048576\n"); (root/"memory.max").write_text(mem_max+"\n")
    (root/"memory.stat").write_text("file 524288\n"); return root

def tool(text):
    path=pathlib.Path(tempfile.mkdtemp())/"nvidia-smi"; path.write_text("#!/bin/sh\n"+text+"\n"); path.chmod(0o755); return str(path)

class Tests(unittest.TestCase):
    def test_fractional_limit_actual_elapsed(self):
        root=cgroup(); real=time.sleep
        with mock.patch.object(ws,"cpu_usage_usec",side_effect=[1_000_000,1_020_000]), \
             mock.patch.object(ws.time,"sleep",side_effect=lambda _: real(0.2)):
            started=time.monotonic(); doc=ws.sample(root,tempfile.mkdtemp(),0,0.01,"missing"); elapsed=time.monotonic()-started
        self.assertEqual(doc["cpu"]["limit_vcpu"],1.5)
        self.assertLess(abs(doc["cpu"]["usage_vcpu"] - 0.02/elapsed), (0.02/elapsed)*0.05)
        self.assertGreater(doc["cpu"]["usage_percent_of_limit"],0)
        self.assertNotIn("usage",doc["cpu"])

    def test_malformed_and_reset(self):
        self.assertEqual(ws.parse_cpu_max(cgroup(cpu_max="malformed"))["status"],"unknown")
        root=cgroup()
        with mock.patch.object(ws,"cpu_usage_usec",side_effect=[5_000_000,1_000_000]), mock.patch.object(ws.time,"sleep"):
            doc=ws.sample(root,tempfile.mkdtemp(),0,0.01,"missing")
        self.assertEqual(doc["cpu"]["status"],"unknown"); self.assertIsNone(doc["cpu"]["usage_vcpu"])

    def test_unlimited_memory_and_disk(self):
        root=cgroup(); mem=ws.read_memory(root)
        self.assertEqual(mem["status"],"unlimited"); self.assertIsNone(mem["limit_bytes"])
        home=pathlib.Path(tempfile.mkdtemp()); disk=ws.read_disk(home,"registered-volume")
        self.assertIsInstance(disk["used_bytes"],int); self.assertEqual(disk["volume"],"registered-volume")
        self.assertEqual(ws.read_disk("/definitely/not/here")["status"],"unknown")

    def test_gpu_none_and_missing(self):
        self.assertEqual(ws.read_gpus(0,"missing")[0],"none")
        self.assertEqual(ws.read_gpus(1,"missing")[0],"unavailable")

    def test_gpu_mismatch_bytes_and_na(self):
        status,gpus=ws.read_gpus(1,tool("printf 'GPU-a, Model, 16384, 1024, 5\\nGPU-b, Model, N/A, N/A, N/A\\n'"))
        self.assertEqual(status,"mismatch"); self.assertEqual(len(gpus),2)
        self.assertEqual(gpus[0]["memory_total_bytes"],16384*1024*1024)
        self.assertEqual(gpus[1]["memory_total_bytes"],None); self.assertEqual(gpus[1]["status"],"unknown")

    def test_text_shows_gpu_and_disk(self):
        document=ws.sample(cgroup(),tempfile.mkdtemp(),1,0,tool("printf 'GPU-a, Model, 100, 10, 5\\n'"),"vol")
        document["expected_gpus"]=1; text=ws.render_text(document)
        self.assertIn("uuid=GPU-a",text); self.assertIn("memory_total_bytes=",text)
        self.assertIn("total_bytes=",text); self.assertIn("used_bytes=",text)

    def test_cgroup_v1_unsupported(self):
        root=pathlib.Path(tempfile.mkdtemp())
        result=subprocess.run([sys.executable,str(HERE/"workspace-status.py"),"--cgroup-root",str(root),
                               "--home",tempfile.mkdtemp(),"--interval","0"],capture_output=True,text=True)
        self.assertEqual(result.returncode,2); self.assertEqual(json.loads(result.stdout)["cpu"]["status"],"unsupported")

if __name__=="__main__": unittest.main()
