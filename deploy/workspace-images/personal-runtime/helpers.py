"""Installable restricted execution helpers.

Run on a trusted node/controller with protected config files. They use fixed ctr actions and
never expose host sockets, privileged containers, arbitrary shell or credentials to workspaces.
"""
from __future__ import annotations
import json, os, pathlib, re, subprocess, sys, tempfile, urllib.parse, urllib.request
try:
    from . import oci, runtime
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import oci, runtime

PROBE_SCRIPT = r'''sh_ok=false; command -v /bin/sh >/dev/null 2>&1 && sh_ok=true
py=false; pip=false; venv=false; tini=false; jup=false; cuda=false; torch=false; cuda_compute=false
if command -v python3 >/dev/null 2>&1; then
    py=true
    # PATH can select the Jupyter server venv. Students install packages
    # into a new venv created with the underlying image interpreter.
    capability=$(python3 -IB - 2>/dev/null <<'R57_VENV'
import os, pathlib, subprocess, sys, tempfile
base = getattr(sys, "_base_executable", None) or sys.executable
env = dict(os.environ, PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
           PYTHONNOUSERSITE="1", PIP_NO_CACHE_DIR="1", PIP_CONFIG_FILE=os.devnull)
with tempfile.TemporaryDirectory(dir="/tmp") as folder:
    subprocess.run([base, "-m", "venv", folder], env=env, check=True,
                   stdout=subprocess.DEVNULL, timeout=22)
    python = pathlib.Path(folder)/"bin"/"python"
    pip = subprocess.run([python, "-m", "pip", "--version"], env=env,
                         stdout=subprocess.PIPE, text=True, timeout=8)
    valid = (pip.returncode==0 and pip.stdout.startswith("pip ") and
             " from "+folder+"/" in pip.stdout and (python.parent/"pip").is_file())
print("pip" if valid else "venv")
R57_VENV
    ) || capability=failed
    case "$capability" in
        pip) venv=true; pip=true ;;
        venv) venv=true ;;
    esac
    python3 -c "import torch; print(torch.__version__)" >/dev/null 2>&1 && torch=true
    python3 -c "import torch; assert torch.cuda.is_available(); x=torch.tensor([1.0],device='cuda'); assert (x+1).item()==2.0" >/dev/null 2>&1 && cuda_compute=true
fi
command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1 && cuda=true
test -x /usr/bin/tini && tini=true
test -d /opt/jupyterlab && jup=true
printf 'R57_PROBE_JSON:{"checks":{"shell":%s,"python":%s,"pip":%s,"venv":%s,"coder_tini":%s,"gpu_driver":%s,"torch":%s,"cuda_compute":%s},"jupyter":%s}\n' "$sh_ok" "$py" "$pip" "$venv" "$tini" "$cuda" "$torch" "$cuda_compute" "$jup"
'''

def _cfg(env_name):
    path=os.environ.get(env_name)
    if not path: raise runtime.JobError("protected config file not configured: "+env_name)
    cfg=json.loads(pathlib.Path(path).read_text())
    return cfg

def _query_job(cfg, action, job_id, lease_id, digest):
    url=cfg.get("w2_url","").rstrip("/"); token=pathlib.Path(cfg["w2_token_file"]).read_text().strip()
    runtime.require(url.startswith("https://") or (url.startswith("http://") and urllib.parse.urlsplit(url).hostname in ("127.0.0.1","localhost")),"helper W2 URL must be HTTPS/loopback test")
    runtime.require(bool(token),"helper W2 token missing")
    q=urllib.parse.urlencode({"action":action,"digest":digest,"lease_id":lease_id})
    req=urllib.request.Request(url+"/internal/r57/jobs/"+urllib.parse.quote(job_id)+"?"+q,headers={"Authorization":"Bearer "+token})
    try:
        with urllib.request.urlopen(req,timeout=20) as resp: data=json.load(resp)
    except Exception: raise runtime.JobError("helper job authorization failed")
    runtime.require(data.get("id")==job_id and data.get("action")==action and data.get("digest")==digest and data.get("lease_id")==lease_id,"helper job/lease mismatch")
    runtime.require(isinstance(data.get("nodes"),list) and data["nodes"],"helper job target nodes missing")
    import time as _time
    exp=data.get("expires_at")
    try:
        exp=float(exp) if isinstance(exp,(int,float)) else __import__("datetime").datetime.fromisoformat(str(exp).replace("Z","+00:00")).timestamp()
    except Exception: raise runtime.JobError("helper job expiry invalid")
    runtime.require(exp>_time.time(),"helper job expired")
    return data

def _ctr(cfg, args):
    runtime.require(isinstance(cfg.get("ctr"),str) and pathlib.Path(cfg["ctr"]).is_file(),"fixed ctr runtime tool not configured")
    proc=subprocess.run([cfg["ctr"],"--namespace",cfg.get("namespace","k8s.io")]+args, capture_output=True, text=True, timeout=cfg.get("timeout",180))
    if proc.returncode!=0: raise runtime.JobError("ctr failed: "+proc.stderr[-200:])
    return proc.stdout

def _list_exact(cfg, ref, digest, media_type):
    out=_ctr(cfg,["images","list"])
    lines=[line.rstrip() for line in out.splitlines() if line.strip()]
    if not lines or not lines[0].startswith("REF"):
        raise runtime.JobError("ctr images list missing header/query evidence")
    matches=[]; malformed=False
    for line in lines[1:]:
        cols=line.split()
        if len(cols)<3: malformed=True; continue
        if cols[0]==ref: matches.append((cols[0],cols[1],cols[2]))
    if malformed: raise runtime.JobError("ctr images list has malformed rows")
    if len(matches)>1: raise runtime.JobError("duplicate image rows for reference")
    if not matches: return None
    _,typ,got=matches[0]
    if got!=digest or typ!=media_type:
        raise runtime.JobError("existing image target differs from approved manifest")
    return matches[0]

def _ensure_ref(cfg, digest, artifact, media_type):
    """Import anonymous OCI using the supported base-name/digests/type list contract."""
    ref="lab.local/personal@"+digest
    existing=_list_exact(cfg, ref, digest, media_type)
    if existing is not None:
        return ref
    _ctr(cfg,["images","import","--base-name","lab.local/personal","--digests","--platform","linux/amd64",str(artifact)])
    imported=_list_exact(cfg, ref, digest, media_type)
    if imported is None: raise runtime.JobError("imported manifest reference is not visible")
    return ref

def _fetch_artifact(cfg, payload):
    """Use an authorized W3 pull when configured; otherwise a protected local transfer path."""
    if cfg.get("w3_url"):
        token=pathlib.Path(cfg["w3_token_file"]).read_text().strip(); runtime.require(bool(token),"W3 helper token missing")
        url=cfg["w3_url"].rstrip("/")+"/v1/artifacts/"+urllib.parse.quote(payload["job_id"])+"/content?"+urllib.parse.urlencode({"digest":payload["digest"]})
        parts=urllib.parse.urlsplit(cfg["w3_url"])
        runtime.require(parts.scheme=="https" or (parts.scheme=="http" and parts.hostname in ("127.0.0.1","localhost")),"helper W3 URL must be HTTPS")
        fd,path=tempfile.mkstemp(prefix="r57-helper-",suffix=".oci"); os.close(fd)
        req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token})
        try:
            with urllib.request.urlopen(req,timeout=120) as resp, open(path,"wb") as out:
                while True:
                    b=resp.read(1024*1024)
                    if not b: break
                    out.write(b)
            return pathlib.Path(path), True
        except Exception:
            pathlib.Path(path).unlink(missing_ok=True); raise runtime.JobError("W3 artifact pull failed")
    path=pathlib.Path(payload.get("artifact",""))
    runtime.require(path.is_file() and not path.is_symlink(),"artifact bytes not accessible")
    return path, False

def _probe(cfg, payload):
    job=_query_job(cfg,"probe",payload["job_id"],payload["lease_id"],payload["digest"])
    ns=cfg.get("namespace") if "namespace" in cfg else "lab-r57-probe"
    runtime.require(isinstance(ns,str) and ns.strip()==ns and ns and ns not in ("k8s.io","default"),
                    "probe namespace must be a dedicated normalized namespace")
    cfg=dict(cfg); cfg["namespace"]=ns
    payload_ref=payload.get("image_ref")
    expected_ref="lab.local/personal@"+payload["digest"]
    runtime.require(payload_ref in (None,expected_ref),"payload image_ref does not match trusted digest")
    artifact,owned=_fetch_artifact(cfg,payload)
    cid="r57-probe-"+payload["job_id"]
    cleanup_error=None
    try:
        info=oci.verify_archive(artifact,payload["digest"])
        uid=int(cfg.get("workspace_uid",1000)); gid=int(cfg.get("workspace_gid",uid))
        _ensure_ref(cfg,payload["digest"],artifact,info["media_type"])
        args=["run","--read-only","--net-host=false","--privileged=false","--user",f"{uid}:{gid}",
              "--cpus",str(cfg.get("cpus",1)),"--memory-limit",str(cfg.get("memory_limit",536870912)),
              "--mount","type=tmpfs,dst=/tmp","--mount","type=tmpfs,dst=/run"]
        if payload.get("pool")=="gpu-standard": args += ["--gpus",str(cfg.get("gpu_count",1))]
        args += [expected_ref,cid,"/bin/sh","-c",PROBE_SCRIPT]
        try:
            out=_ctr(cfg,args)
        finally:
            try: _ctr(cfg,["containers","delete",cid])
            except Exception as exc: cleanup_error=str(exc)
        marker="R57_PROBE_JSON:"
        lines=[line[len(marker):] for line in out.splitlines() if line.startswith(marker)]
        runtime.require(len(lines)==1,"probe did not return structured evidence")
        probe=json.loads(lines[0]); checks=probe.get("checks",{}); required=["shell","python","pip","venv","coder_tini"]
        if payload.get("pool")=="gpu-standard": required += ["gpu_driver","torch","cuda_compute"]
        unverified=[k for k in required if not checks.get(k)]
        if cleanup_error: unverified.append("cleanup")
        _query_job(cfg,"probe",payload["job_id"],payload["lease_id"],payload["digest"])
        selected={k:bool(checks.get(k)) for k in required}; selected["cleanup"]=cleanup_error is None
        reason="" if not unverified else "missing required probe: "+",".join(unverified)+(("; cleanup: "+cleanup_error[:100]) if cleanup_error else "")
        return {"ok":not unverified,"checks":selected,"jupyter":bool(probe.get("jupyter",False)),
                "unverified":unverified,"reason":reason,"lease_id":job["lease_id"]}
    finally:
        if owned: artifact.unlink(missing_ok=True)

def _prepare(cfg, payload, node_arg=None):
    cfg=dict(cfg); cfg["namespace"]="k8s.io"
    node=cfg.get("node_name"); request_nodes=payload.get("nodes",[]); runtime.require(isinstance(node,str) and node and node in request_nodes,"node helper target node mismatch")
    runtime.require(node_arg is None or node_arg==node,"--node does not match this helper's configured node")
    job=_query_job(cfg,"prepare",payload["job_id"],payload["lease_id"],payload["digest"])
    runtime.require(node in job["nodes"],"node not in authorized job target set")
    artifact,owned=_fetch_artifact(cfg,payload)
    try:
        info=oci.verify_archive(artifact,payload["digest"])
        ref=_ensure_ref(cfg,payload["digest"],artifact,info["media_type"])
        crictl=cfg.get("crictl"); runtime.require(isinstance(crictl,str) and pathlib.Path(crictl).is_file(),"fixed crictl runtime tool not configured")
        proc=subprocess.run([crictl,"inspecti","--output","json",ref],capture_output=True,text=True,timeout=cfg.get("timeout",180))
        runtime.require(proc.returncode==0,"CRI visibility inspect failed: "+proc.stderr[-150:])
        try: cri=json.loads(proc.stdout)
        except Exception: raise runtime.JobError("CRI inspect output invalid")
        status=cri.get("status") if isinstance(cri,dict) else None
        runtime.require(isinstance(status,dict),"CRI status object missing")
        if "id" in status: runtime.require(status.get("id")==info["config_digest"],"CRI status.id config digest mismatch")
        repos=status.get("repoDigests")
        runtime.require(isinstance(repos,list) and ref in repos,"CRI status.repoDigests lacks exact reference")
        _query_job(cfg,"prepare",payload["job_id"],payload["lease_id"],payload["digest"])
        return {"ok":True,"node":node,"nodes":[node],"checks":{"cri_digest":True,"cri_visibility":True,"artifact_verified":True},
                "jupyter":bool(job.get("jupyter",False)),"lease_id":job["lease_id"],"image_ref":ref}
    finally:
        if owned: artifact.unlink(missing_ok=True)

def main(kind, node=None):
    try:
        payload=json.loads(sys.stdin.read())
        cfg=_cfg("LAB_R57_PROBE_CONFIG" if kind=="probe" else "LAB_R57_NODE_CONFIG")
        result=_probe(cfg,payload) if kind=="probe" else _prepare(cfg,payload,node)
        print(json.dumps(result,ensure_ascii=False)); return 0 if result.get("ok") else 1
    except Exception as exc:
        print(json.dumps({"ok":False,"checks":{},"jupyter":False,"reason":str(exc)[:300], "lease_id": payload.get("lease_id","") if isinstance(locals().get("payload"),dict) else ""},ensure_ascii=False)); return 1
