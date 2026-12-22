"""R57 protocol client, controlled probe/prepare adapter and fake nodes (no host image execution)."""
from __future__ import annotations
import json, os, pathlib, time, urllib.parse, urllib.request
try:
    from . import oci
except ImportError:
    import oci

class JobError(ValueError):
    pass
def require(ok,msg):
    if not ok: raise JobError(msg)

def _parse_expiry(value):
    if isinstance(value,(int,float)): return value
    if isinstance(value,str) and value:
        try:
            from datetime import datetime, timezone
            return datetime.fromisoformat(value.replace("Z","+00:00")).astimezone(timezone.utc).timestamp()
        except Exception: pass
    raise JobError("expires_at invalid")

class Job:
    def __init__(self,id,action,digest,pool,nodes,expires_at,lease_id="",jupyter=False):
        require(isinstance(id,str) and id, "job id required")
        require(action in ("probe","prepare"), "action must be probe/prepare")
        require(isinstance(digest,str) and digest.startswith("sha256:") and len(digest)==71 and all(c in "0123456789abcdef" for c in digest[7:]), "canonical digest required")
        require(pool in ("cpu","gpu-standard"), "pool invalid")
        require(isinstance(nodes,list) and nodes and all(isinstance(n,str) and n for n in nodes), "node set required")
        require(isinstance(lease_id,str) and lease_id, "lease_id required")
        self.id,self.action,self.digest,self.pool,self.nodes,self.expires_at,self.lease_id,self.jupyter=id,action,digest,pool,nodes,_parse_expiry(expires_at),lease_id,bool(jupyter)

class Executor:
    """Interface; production must delegate to a restricted runtime service, never run image entrypoints."""
    def probe(self,ref,spec,artifact=None,job=None):
        raise NotImplementedError
    def prepare(self,ref,digest,nodes,artifact=None,job=None):
        raise NotImplementedError

class FakeExecutor(Executor):
    def __init__(self,probe_result=None,fail=None): self.probe_result=probe_result or {}; self.fail=fail; self.calls=[]
    def probe(self,ref,spec,artifact=None,job=None):
        self.calls.append(("probe",ref,spec,artifact))
        if self.fail: raise JobError(self.fail)
        return dict(self.probe_result)
    def prepare(self,ref,digest,nodes,artifact=None,job=None):
        self.calls.append(("prepare",ref,digest,tuple(nodes),artifact))
        if self.fail: raise JobError(self.fail)
        return list(nodes)

class NodeAdapter:
    def __init__(self, nodes): self.nodes=set(nodes); self.cache={}
    def prepare(self,ref,digest,nodes):
        require(set(nodes).issubset(self.nodes), "unknown target node")
        for n in nodes: self.cache[(n,digest)]=ref
        return list(nodes)
    def cleanup(self,digest,nodes):
        for n in nodes: self.cache.pop((n,digest),None)

class FileJobClient:
    """Local protocol/test double for W2 /internal/r57/jobs; production uses HTTPS+Bearer."""
    def __init__(self, directory): self.directory=pathlib.Path(directory)
    def get(self,job_id,action,digest,lease_id=None):
        path=self.directory/(job_id+"."+action+".json")
        require(path.is_file(),"job not found/not current")
        data=json.loads(path.read_text())
        require(data.get("id")==job_id and data.get("action")==action and data.get("digest")==digest,"job mismatch/expired")
        require(lease_id is not None and data.get("lease_id")==lease_id,"lease mismatch/not current")
        return Job(job_id,action,digest,data.get("pool","cpu"),data.get("nodes",[]),data.get("expires_at",""),lease_id,data.get("jupyter",False))

def run_job(req, client, artifact_fetch, executor, allowed_nodes, now=None):
    result={"id":req.get("id","") if isinstance(req,dict) else "", "digest":req.get("digest","") if isinstance(req,dict) else "", "ok":False,"checks":[],"jupyter":False}
    try:
        require(isinstance(req,dict) and set(("action","id","digest","pool")).issubset(req), "request fields missing")
        action=req["action"]; require(action in ("probe","prepare"),"unsupported action")
        require(isinstance(req.get("lease_id"),str) and req["lease_id"],"lease_id required")
        job=client.get(req["id"],action,req["digest"],req["lease_id"])
        require(job.lease_id==req["lease_id"],"lease mismatch")
        require(job.pool==req["pool"],"pool mismatch")
        require(isinstance(job.nodes,list) and job.nodes and set(job.nodes).issubset(set(allowed_nodes)),"job target node missing/not approved")
        current=now if now is not None else time.time()
        if current>job.expires_at: raise JobError("job expired")
        result={"id":job.id,"digest":job.digest,"lease_id":job.lease_id,"ok":False,"checks":[],"jupyter":False}
        artifact=artifact_fetch(job.id,job.digest)
        info=oci.verify_archive(artifact,job.digest)
        if action=="probe":
            spec=dict(expected_uid=1000,expected_gid=1000,pool=job.pool,read_only_root=True,tmp_writable=True)
            out=executor.probe("lab.local/personal@"+job.digest,spec,artifact=artifact,job=job)
            checks=[]
            for name,ok in out.get("checks",{}).items(): checks.append({"name":name,"ok":bool(ok)})
            unverified=out.get("unverified",[])
            jupyter=bool(out.get("jupyter",False))
            result.update(ok=bool(out.get("ok",False)) and not unverified,checks=checks,jupyter=jupyter)
            if unverified: result["reason"]="unverified: "+",".join(unverified)
            if not out.get("ok",False): result["reason"]=out.get("reason","probe failed")
        else:
            job2=client.get(job.id,action,job.digest,job.lease_id)
            if job2.nodes!=job.nodes or job2.digest!=job.digest or job2.action!=action: raise JobError("job node set/lease changed")
            nodes=executor.prepare("lab.local/personal@"+job.digest,job.digest,job.nodes,artifact=artifact,job=job)
            require(isinstance(nodes,list) and nodes and set(nodes)==set(job.nodes),"not all target nodes ready")
            job3=client.get(job.id,action,job.digest,job.lease_id)
            if job3.nodes!=job.nodes: raise JobError("job changed during prepare")
            result.update(ok=True,lease_id=job.lease_id,jupyter=bool(job.jupyter),nodes=nodes,image_ref="lab.local/personal@"+job.digest,checks=[{"name":"nodes_ready","ok":True}])
        return result
    except Exception as exc:
        result["reason"]=str(exc)[:300]; return result
