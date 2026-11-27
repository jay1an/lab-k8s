#!/usr/bin/env python3
"""Repair only r22a's confirmed empty root-owned dev directory, as its owner."""
import json
import os
import shlex
import subprocess
import uuid

from common import ROOT, BUNDLE, BASE, browser_for, private_write


def main():
    os.umask(0o077)
    out = ROOT / "target/review-r24"
    config = out / "member-cli"
    config.mkdir(mode=0o700, parents=True, exist_ok=True)
    account = next(a for a in json.loads((BUNDLE / "private/accounts.json").read_text())["accounts"]
                   if a["username"] == "r22a")
    probe = ".lab-r24-write-" + uuid.uuid4().hex
    with browser_for(account) as browser:
        before = browser.api("GET", "/api/v2/lab/platform/workspaces")["items"]
        if any(w["status"] != "running" or w["agent_status"] != "connected" for w in before):
            raise ValueError("only inspect already running connected workspaces")
        token = next(c.value for c in browser.jar if c.name == "coder_session_token"
                     and c.domain.lstrip(".") == "coder-candidate.lab.internal")
        env = {k: v for k, v in os.environ.items() if not k.startswith("CODER_")}
        env.update(CODER_SESSION_TOKEN=token, CODER_URL=BASE, CODER_USE_KEYRING="false",
                   CODER_CLIENT_TLS_CA_FILE=str(ROOT / "docs/coordination/executed/A1/candidate-ca.crt"),
                   NO_PROXY=os.environ.get("NO_PROXY", "") + ",coder-candidate.lab.internal")
        env["no_proxy"] = env["NO_PROXY"]

        def run(workspace, code):
            cli = "/home/jay1an/coder/target-r9f/release-20261116T134342/runtime-pack/bin/coder"
            r = subprocess.run([cli, "--global-config", str(config), "ssh", "--disable-autostart", "--wait=no",
                                workspace, "--", "python3 -c " + shlex.quote(code)], env=env,
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=35)
            if r.returncode:
                private_write(out / "dev-repair-failure.json", {"workspace": workspace, "stderr": r.stderr})
                raise RuntimeError("owner repair command failed; inspect protected evidence")
            return json.loads(r.stdout)

        repair = '''import os,stat,json,uuid
from pathlib import Path
assert os.getuid()==31011 and os.getgid()==31011
p=Path('/home/r22a/dev');s=p.lstat()
assert stat.S_ISDIR(s.st_mode) and not p.is_symlink()
backup=None
if s.st_uid!=os.getuid():
 assert s.st_uid==0 and s.st_gid==0 and stat.S_IMODE(s.st_mode)==0o755
 assert next(os.scandir(p),None) is None, 'directory is no longer empty; refuse to alter it'
 backup=p.parent/('.dev-before-r24-'+uuid.uuid4().hex)
 os.rename(p,backup)
 try:os.mkdir(p,0o700)
 except BaseException:
  os.rename(backup,p);raise
s=p.stat()
assert s.st_uid==31011 and s.st_gid==31011 and os.access(p,os.W_OK)
probe=p/PROBE
with probe.open('x') as f:f.write('r24-write-ok\\n');f.flush();os.fsync(f.fileno())
print(json.dumps({'repaired':backup is not None,'uid':s.st_uid,'gid':s.st_gid,'mode':oct(stat.S_IMODE(s.st_mode)),'empty_original_preserved':str(backup) if backup else None,'write_fsync':True}))
'''.replace("PROBE", repr(probe))
        result = run("r22-home-a1", repair)
        try:
            result["second_workspace"] = run("r22-home-a2", '''import os,json
from pathlib import Path
assert os.getuid()==31011 and os.getgid()==31011
p=Path('/home/r22a/dev')/PROBE
assert p.read_text()=='r24-write-ok\\n'
with p.open('a') as f:f.write('a2-ok\\n');f.flush();os.fsync(f.fileno())
print(json.dumps({'shared_read_write':True,'uid':os.getuid()}))
'''.replace("PROBE", repr(probe)))
        finally:
            run("r22-home-a1", "import json;from pathlib import Path;p=Path('/home/r22a/dev')/" + repr(probe)
                + ";p.unlink(missing_ok=True);print(json.dumps({'own_probe_removed':True}))")
        after = browser.api("GET", "/api/v2/lab/platform/workspaces")["items"]
        if [(w["id"], w["status"], w["agent_status"]) for w in before] != [(w["id"], w["status"], w["agent_status"]) for w in after]:
            raise ValueError("workspace status changed during repair")
        private_write(out / "dev-repair-result.json", result)
        print(json.dumps(result))


if __name__ == "__main__":
    main()
