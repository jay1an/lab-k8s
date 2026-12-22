"""Production-shaped controlled adapters; no shell, no privileged Pod or host socket."""
from __future__ import annotations
import json, os, pathlib, subprocess, tempfile, urllib.parse, urllib.request
try:
    from . import runtime
except ImportError:
    import runtime

class ControlledExecutor(runtime.Executor):
    """Fixed helper binary protocol. Helper owns isolated probe/CRI prep; this process never runs image entrypoints."""
    def __init__(self, probe_helper, node_helpers, allowed_nodes, timeout=120):
        self.probe_helper=str(probe_helper)
        if isinstance(node_helpers, str): node_helpers={"*": node_helpers}
        self.node_helpers={str(k):str(v) for k,v in node_helpers.items()}
        if not pathlib.Path(self.probe_helper).is_file() or any(not pathlib.Path(v).is_file() for v in self.node_helpers.values()):
            raise runtime.JobError("controlled probe/node helper is not installed")
        self.allowed_nodes=set(allowed_nodes); self.timeout=timeout
    def probe(self,ref,spec,artifact=None,job=None):
        runtime.require(job is not None and artifact is not None,"probe requires job/artifact")
        payload={"action":"probe","job_id":job.id,"lease_id":job.lease_id,"digest":job.digest,
                 "pool":job.pool,"nodes":job.nodes,"image_ref":ref,"spec":spec,"artifact":str(artifact)}
        proc=subprocess.run([self.probe_helper], input=json.dumps(payload), text=True, capture_output=True, timeout=self.timeout)
        if proc.returncode!=0: raise runtime.JobError("controlled probe failed: "+proc.stderr[-200:])
        out=json.loads(proc.stdout); runtime.require(isinstance(out,dict),"probe result invalid")
        return out
    def prepare(self,ref,digest,nodes,artifact=None,job=None):
        runtime.require(job is not None and artifact is not None,"prepare requires job/artifact")
        runtime.require(set(nodes).issubset(self.allowed_nodes),"node not allowed")
        required={n: self.node_helpers.get(n, self.node_helpers.get("*")) for n in nodes}
        runtime.require(all(required.values()),"a target node has no configured restricted helper")
        runtime.require(len(set(required.values()))==len(nodes),"two target nodes point to the same helper endpoint")
        ready=[]
        for node in nodes:
            payload={"action":"prepare","job_id":job.id,"lease_id":job.lease_id,"digest":digest,
                     "pool":job.pool,"image_ref":ref,"nodes":[node],"node":node,"artifact":str(artifact)}
            proc=subprocess.run([required[node],"--node",node], input=json.dumps(payload), text=True, capture_output=True, timeout=self.timeout)
            if proc.returncode!=0: raise runtime.JobError("controlled node prepare failed: "+proc.stderr[-200:])
            out=json.loads(proc.stdout); runtime.require(out.get("ok") is True and out.get("nodes")==[node],"node prepare not ready")
            ready.extend(out.get("nodes",[]))
        return ready

class HttpArtifact:
    """Stream W3 content to a temporary file; never assumes an existing local artifact."""
    def __init__(self, base_url, token_file):
        self.base=base_url.rstrip("/"); self.token=pathlib.Path(token_file)
        u=urllib.parse.urlsplit(self.base)
        runtime.require(u.scheme=="https" or (u.scheme=="http" and u.hostname in ("127.0.0.1","localhost")),"W3 URL must be HTTPS (loopback HTTP only for tests)")
    def fetch(self, job_id, digest):
        token=self.token.read_text().strip(); runtime.require(bool(token),"empty W3 token")
        url=self.base+"/v1/artifacts/"+urllib.parse.quote(job_id)+"/content?digest="+urllib.parse.quote(digest)
        req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token})
        fd,path=tempfile.mkstemp(prefix="r57-artifact-",suffix=".oci"); os.close(fd)
        try:
            with urllib.request.urlopen(req,timeout=120) as resp, open(path,"wb") as out:
                while True:
                    chunk=resp.read(1024*1024)
                    if not chunk: break
                    out.write(chunk)
            return pathlib.Path(path)
        except Exception:
            pathlib.Path(path).unlink(missing_ok=True); raise runtime.JobError("W3 artifact download failed")

class HttpJobClient:
    def __init__(self, base_url, token_file):
        self.base=base_url.rstrip("/"); self.token=pathlib.Path(token_file)
        u=urllib.parse.urlsplit(self.base)
        runtime.require(u.scheme=="https" or (u.scheme=="http" and u.hostname in ("127.0.0.1","localhost")),"W2 job URL must be HTTPS (loopback HTTP only for tests)")
    def get(self, job_id, action, digest, lease_id=None):
        runtime.require(lease_id is not None and lease_id,"lease_id required")
        token=self.token.read_text().strip(); runtime.require(bool(token),"empty W2 token")
        q={"action":action,"digest":digest,"lease_id":lease_id}
        url=self.base+"/internal/r57/jobs/"+urllib.parse.quote(job_id)+"?"+urllib.parse.urlencode(q)
        req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token})
        try:
            with urllib.request.urlopen(req,timeout=20) as resp: data=json.load(resp)
        except Exception: raise runtime.JobError("job query failed")
        runtime.require(data.get("lease_id")==lease_id,"lease not current")
        return runtime.Job(data.get("id",""),data.get("action",""),data.get("digest",""),data.get("pool","cpu"),data.get("nodes",[]),data.get("expires_at",""),lease_id,data.get("jupyter",False))
