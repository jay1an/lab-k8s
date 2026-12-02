import importlib.util, json, os, pathlib, pty, select, struct, subprocess, sys, termios, time, unittest, fcntl
HERE=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("monitor", HERE/"workspace-monitor.py")
mon=importlib.util.module_from_spec(spec); spec.loader.exec_module(mon)

class Tests(unittest.TestCase):
    def test_cpu_percent_and_reuse(self):
        prev={7:{"starttime":1,"ticks":100}}
        # 200 ticks = 2s CPU over 2s elapsed, limit 2 vCPU => 50%
        self.assertEqual(mon.cpu_percent(7,1,300,prev,2.0,2.0),50.0)
        self.assertEqual(mon.cpu_percent(7,2,300,prev,2.0,2.0),0.0)  # PID reused
        self.assertEqual(mon.cpu_percent(7,1,50,prev,2.0,2.0),0.0)   # counter decreased

    def test_units_and_text(self):
        self.assertEqual(mon.units(1048576),"1.0 MiB")
        doc={"collected_at":"x","cpu":{"status":"fresh","limit_vcpu":2,"usage_vcpu":0.1,"usage_percent_of_limit":5},"memory":{"status":"fresh","limit_bytes":1024**3,"used_bytes":1024**2,"includes_cache":True},"disk":{"status":"fresh","path":"/home/x","total_bytes":1024**3,"used_bytes":1024**2,"available_bytes":1024**3-1024**2},"expected_gpus":1}
        proc={"processes":[{"pid":1,"comm":"bash","cpu_percent":1.2,"rss":1024,"rss_percent":0.1,"state":"R"}],"gpus_status":"fresh","gpus":[{"uuid":"GPU-a","model":"M","memory_used_bytes":1024**2,"memory_total_bytes":1024**3,"utilization_percent":3}]}
        text=mon.render_text(doc,proc)
        self.assertIn("工作区资源监控",text); self.assertIn("GPU-a",text); self.assertIn("个人盘",text)
        self.assertIn("MiB",text); self.assertNotIn("\\n",text)

    def test_pty_tui_quit_and_narrow(self):
        for cols,rows in ((100,30),(40,12)):
            master,slave=pty.openpty()
            fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",rows,cols,0,0))
            env=dict(os.environ,TERM="xterm")
            proc=subprocess.Popen([sys.executable,str(HERE/"workspace-monitor.py"),"--interval","0.2"],stdin=slave,stdout=slave,stderr=slave,env=env,close_fds=True)
            os.close(slave)
            output=b""; deadline=time.time()+3
            while time.time()<deadline:
                ready,_,_=select.select([master],[],[],0.2)
                if ready:
                    try: output+=os.read(master,65536)
                    except OSError: break
                if b"q " in output or b"q" in output and b"GPU" in output: break
            os.write(master,b"q")
            proc.wait(timeout=5)
            try: rest=os.read(master,65536); output+=rest
            except OSError: pass
            os.close(master)
            self.assertEqual(proc.returncode,0,output[-400:])
            self.assertIn("工作区资源监控",output.decode(errors="ignore"))
            self.assertNotIn("Traceback",output.decode(errors="ignore"))

    def test_collect_continuous_cpu_and_gpu_semantics(self):
        import subprocess, sys, time
        child = subprocess.Popen([sys.executable, "-c", "import time\nend=time.monotonic()+1.0\nwhile time.monotonic()<end: pass"])
        try:
            mon.LAST = {}
            def sample():
                rows = [p for p in mon.read_processes() if p["pid"] == child.pid]
                return mon.collect(rows, 1024**3, 2, 0, "missing-tool", "v")["processes"][0]
            first = sample(); time.sleep(0.3); second = sample()
            self.assertGreater(second["ticks"], first["ticks"])
            self.assertGreater(second["cpu_percent"], 0)
        finally:
            child.terminate(); child.wait(timeout=3)
        doc = {"collected_at":"x","expected_gpus":1,"cpu":{"status":"fresh","limit_vcpu":2,"usage_vcpu":0.1,"usage_percent_of_limit":5},"memory":{"status":"unknown"},"disk":{"status":"fresh","path":"/x","total_bytes":1,"used_bytes":0,"available_bytes":1}}
        mismatch = mon.render_text(doc, {"processes":[],"gpus_status":"mismatch","gpus":[{"uuid":"GPU-other","model":"M"}]})
        self.assertNotIn("GPU-other", mismatch)
        unavailable = mon.render_text(doc, {"processes":[],"gpus_status":"unavailable","gpus":[]})
        self.assertNotIn("未分配", unavailable); self.assertNotIn("无上限", unavailable)
        self.assertIn("未知", unavailable)

    def test_json_has_no_process_table(self):
        result=subprocess.run([sys.executable,str(HERE/"workspace-monitor.py"),"--format","json","--interval","0"],capture_output=True,text=True)
        document=json.loads(result.stdout)
        self.assertEqual(document["schema_version"],1)
        self.assertNotIn("processes",document)
        self.assertFalse(result.stdout.startswith("\x1b"))

if __name__=="__main__": unittest.main()
