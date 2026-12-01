#!/usr/bin/env python3
"""Use one new temporary member workspace to verify R31; never rebuild existing ones."""
import glob
import json
import os
from pathlib import Path
import shlex
import subprocess
import time
import uuid

from common import ROOT, BASE, BUNDLE, browser_for, private_write, kubeops
from workspace_template_r31 import TEMPLATE

PACKAGE = ROOT / "target/prepare-control-r31q"
OWNER = "0a985f29-705f-46bb-bf6d-caf0e8915d62"


def await_state(browser, row, expected, timeout=300):
    deadline = time.monotonic() + timeout
    previous = None
    while time.monotonic() < deadline:
        ws = browser.api("GET", "/api/v2/workspaces/" + row["id"])
        if ws["owner_id"] != OWNER or ws["name"] != row["name"]:
            raise ValueError("temporary workspace identity changed")
        build = ws["latest_build"]
        status = build["status"]
        if status != previous:
            print("temporary workspace " + status, flush=True); previous = status
        if build["job"]["status"] in ("failed", "canceled"):
            private_write(PACKAGE / "evidence/trial-build-failure.json", {
                "build_id": build["id"], "status": build["job"]["status"], "error": build["job"].get("error")})
            raise RuntimeError("temporary build failed; inspect protected evidence")
        agents = [a for resource in build.get("resources", []) for a in resource.get("agents", [])]
        if status == expected and (expected != "running" or any(a.get("status") == "connected" for a in agents)):
            return ws
        time.sleep(3)
    raise TimeoutError("temporary workspace did not reach " + expected)


def member_ssh(browser, row):
    token = next(c.value for c in browser.jar if c.name == "coder_session_token"
                 and c.domain.lstrip(".") == "coder-candidate.lab.internal")
    config = PACKAGE / "private/trial-ssh"
    config.mkdir(mode=0o700, exist_ok=True)
    env = {k:v for k,v in os.environ.items() if not k.startswith("CODER_")}
    env.update(CODER_SESSION_TOKEN=token, CODER_URL=BASE, CODER_USE_KEYRING="false",
        CODER_CLIENT_TLS_CA_FILE=str(ROOT / "docs/coordination/executed/A1/candidate-ca.crt"))
    env["NO_PROXY"] = env.get("NO_PROXY", "") + ",coder-candidate.lab.internal"
    env["no_proxy"] = env["NO_PROXY"]
    cli = "/home/jay1an/coder/target-r9f/release-20261116T134342/runtime-pack/bin/coder"
    result = subprocess.run([cli, "--global-config", str(config), "ssh", "--disable-autostart", "--wait=no",
        row["name"], "--", "workspace-status --format json"], env=env, stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=100)
    private_write(PACKAGE / "evidence/trial-ssh.json", {"exit_code":result.returncode,"stderr":result.stderr})
    if result.returncode:raise RuntimeError("member SSH/CLI failed; inspect protected evidence")
    return json.loads(result.stdout)


def main():
    accounts = json.loads((BUNDLE / "private/accounts.json").read_text())
    if isinstance(accounts, dict):accounts=accounts.get("accounts",list(accounts.values()))
    account = next(a for a in accounts if a["coder_user_id"] == OWNER)
    version = json.loads((PACKAGE / "template/activated.json").read_text())["new_version_id"]
    marker = PACKAGE / "evidence/temporary-workspace.json"
    if marker.exists():raise ValueError("this trial already has a recorded workspace; inspect it before another run")
    row = {"name":"r31-check-"+uuid.uuid4().hex[:8],"owner":OWNER,"namespace":"coder-u-"+OWNER}
    with browser_for(account) as browser:
        template = browser.api("GET", "/api/v2/templates/"+TEMPLATE)
        if template["active_version_id"]!=version:raise ValueError("R31 template is not active")
        params = browser.api("GET", "/api/v2/templateversions/"+version+"/rich-parameters")
        values = {p["name"]:p.get("default_value","") for p in params}
        values.update(cpu="1",memory="2",gpu_count="0",host="lab-t4-02")
        ws=browser.api("POST","/api/v2/users/"+OWNER+"/workspaces",{
            "template_id":TEMPLATE,"name":row["name"],
            "rich_parameter_values":[{"name":k,"value":v} for k,v in values.items()]},expected=(201,))
        row["id"]=ws["id"];private_write(marker,row)
        try:
            ws=await_state(browser,row,"running")
            if ws["latest_build"]["template_version_id"]!=version:raise ValueError("temporary build used another version")
            pods=json.loads(kubeops.kube(["-n",row["namespace"],"get","pods","-l","lab.example/workspace-id="+row["id"],"-o","json"]))["items"]
            pod=next(p for p in pods if p["status"].get("phase")=="Running" and not p["metadata"].get("deletionTimestamp"))
            if pod["spec"]["nodeName"]!="lab-t4-02":raise ValueError("unexpected trial node")
            row.update(pod=pod["metadata"]["name"],pod_uid=pod["metadata"]["uid"],build_id=ws["latest_build"]["id"])
            private_write(marker,row)
            claims=[v["persistentVolumeClaim"]["claimName"] for v in pod["spec"]["volumes"] if "persistentVolumeClaim" in v]
            if set(claims)!={"home-"+OWNER.replace("-",""),"models","datasets"}:raise ValueError("unexpected mounted claims")
            code='''import errno,glob,json,os,socket,tempfile,uuid
from pathlib import Path
home=Path(os.environ['HOME']); uid=os.getuid(); assert uid==31011 and os.getgid()==31011
f=tempfile.NamedTemporaryFile(prefix='.r31-check-',dir=home,delete=False); p=Path(f.name)
try:
 f.write(b'controlled r31 probe'); f.flush(); os.fsync(f.fileno()); f.close(); assert p.read_bytes()==b'controlled r31 probe'
finally:
 f.close(); p.unlink(missing_ok=True)
public={}
for name in ('models','datasets'):
 d=Path('/')/name; fs=os.statvfs(d); count=0
 with os.scandir(d) as it:
  for entry in it:
   count+=1
   if count>=3:break
 probe=d/('.r31-deny-'+uuid.uuid4().hex); error=None
 try:
  fd=os.open(probe,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd); probe.unlink(); raise AssertionError('public mount unexpectedly writable')
 except OSError as e:
  assert e.errno in (errno.EROFS,errno.EACCES),e; error=e.errno
 public[name]={'readable':True,'readonly':bool(fs.f_flag & os.ST_RDONLY),'write_errno':error,'entries_sampled':count}
 assert public[name]['readonly']
try:
 s=socket.create_connection(('192.168.1.201',2049),timeout=2); s.close(); direct=True
except OSError:direct=False
assert not direct,'workspace can bypass public mounts with a direct NAS connection'
assert not glob.glob('/dev/nvidia*'),'CPU workspace unexpectedly sees NVIDIA devices'
print(json.dumps({'uid':uid,'gid':os.getgid(),'home':str(home),'home_write_read':True,'public':public,'direct_nas_connection':direct,'gpu_devices':[]}))'''
            raw=kubeops.kube(["-n",row["namespace"],"exec",row["pod"],"-c","dev","--","python3","-c",code],timeout=35)
            io=json.loads(raw);private_write(PACKAGE/"evidence/trial-storage.json",io)
            cli=member_ssh(browser,row)
            if cli.get("workspace_id")!=row["id"] or cli.get("owner_id")!=OWNER:raise ValueError("CLI identity mismatch")
            if cli["cpu"]["limit_vcpu"]!=1 or cli["memory"]["limit_bytes"]!=2<<30:raise ValueError("CLI resource limits mismatch")
            private_write(PACKAGE/"evidence/trial-cli.json",cli)
            deadline=time.monotonic()+100
            while time.monotonic()<deadline:
                usage=browser.api("GET","/api/v2/lab/platform/workspaces/"+row["id"]+"/usage")
                if usage["status"]=="fresh":break
                time.sleep(3)
            else:raise TimeoutError("official Agent runtime metadata did not become fresh")
            if usage["cpu"]["limit_vcpu"]!=1 or usage["memory"]["limit_bytes"]!=2<<30 or usage["gpus_status"]!="none":raise ValueError("Portal runtime usage mismatch")
            private_write(PACKAGE/"evidence/trial-usage.json",usage)
            result={"workspace_id":row["id"],"node":"lab-t4-02","agent_connected":True,"storage":io,"cli":True,"usage_status":usage["status"]}
            private_write(PACKAGE/"evidence/trial-passed.json",result);print(json.dumps(result),flush=True)
        finally:
            current=browser.api("GET","/api/v2/workspaces/"+row["id"])
            if current["owner_id"]!=OWNER or current["name"]!=row["name"]:raise ValueError("refuse to clean an unrelated workspace")
            if current["latest_build"]["status"]!="stopped":
                browser.api("POST","/api/v2/workspaces/"+row["id"]+"/builds",{"transition":"stop"},expected=(201,))
                await_state(browser,row,"stopped")
            browser.api("POST","/api/v2/workspaces/"+row["id"]+"/builds",{"transition":"delete"},expected=(201,))
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                status,_,raw=browser.request("GET",BASE+"/api/v2/workspaces/"+row["id"],expected=(200,410))
                me=browser.api("GET","/api/v2/lab/platform/me"); ledger=me["usage"]
                if status==410 and all(ledger[group][dimension]==0 for group in ['usage','reserved'] for dimension in ['workspaces','cpu_millicores','memory_bytes']):
                    row.update(cleaned_up=True,resources_released=True);private_write(marker,row);print('temporary resources released; personal Home retained',flush=True);break
                time.sleep(3)
            else:raise TimeoutError("temporary resources are not yet confirmed released; inspect rather than editing the ledger")


if __name__=="__main__":main()
