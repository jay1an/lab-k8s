#!/usr/bin/env python3
"""Exercise shared-Home startup with equal PIDs, as in separate Pod namespaces."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("--source", type=Path, required=True)
args = parser.parse_args()
source = args.source.resolve() / "deploy/coder-pilot/workspace/scripts/ensure-dev.sh"
assert os.geteuid() != 0, "use an ordinary user, never host root"
root = Path(__file__).resolve().parents[3]
out = root / "target/review-r26"
out.mkdir(mode=0o700, parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(prefix="shared-home-", dir=out) as temporary:
    home = Path(temporary)
    (home / "dev").mkdir(mode=0o700)
    (home / "dev/keep").write_text("existing-user-data")
    script = home / "startup.sh"
    # Substitute only the shell PID token to model identical PIDs in two Pods.
    # All filesystem operations and the actual helper otherwise remain intact.
    script.write_text(source.read_text().replace("$$", "42"))
    bindir = home / "bin"
    bindir.mkdir()
    mkdir = bindir / "mkdir"
    mkdir.write_text("#!/usr/bin/python3\n" + '''import os,sys,subprocess,time
from pathlib import Path
args=sys.argv[1:]; home=Path(os.environ['LAB_HOME']); ident=os.environ['R26_PROBE_ID']
probe=str(home/'dev/.lab-home-init-42')
if args==[probe]:
 (home/('entered-'+ident)).touch()
 deadline=time.monotonic()+3
 while not all((home/('entered-'+i)).exists() for i in ('a','b')):
  if time.monotonic()>deadline:raise SystemExit('probe barrier timed out')
  time.sleep(.01)
 result=subprocess.run(['/usr/bin/mkdir',*args])
 (home/('attempted-'+ident)).touch()
 while not all((home/('attempted-'+i)).exists() for i in ('a','b')):
  if time.monotonic()>deadline:raise SystemExit('probe completion timed out')
  time.sleep(.01)
 raise SystemExit(result.returncode)
os.execv('/usr/bin/mkdir',['mkdir',*args])
''')
    mkdir.chmod(0o755)
    processes = []
    try:
        for ident in ("a", "b"):
            env = {**os.environ, "LAB_HOME": str(home), "R26_PROBE_ID": ident,
                   "PATH": str(bindir) + ":" + os.environ["PATH"]}
            processes.append(subprocess.Popen(["/bin/sh", str(script)], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        results = []
        for process in processes:
            stdout, stderr = process.communicate(timeout=8)
            results.append({"exit": process.returncode, "stdout": stdout, "stderr": stderr})
        kept = (home / "dev/keep").read_text() == "existing-user-data"
        result = {"same_pid_simulation": True, "real_pid_namespaces": False,
                  "existing_file_preserved": kept, "processes": results,
                  "passed": kept and all(p["exit"] == 0 for p in results)}
        (out / "parallel-dev.json").write_text(json.dumps(result, indent=2) + "\n")
        print(json.dumps(result))
        raise SystemExit(0 if result["passed"] else 1)
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
