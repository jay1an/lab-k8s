#!/usr/bin/env python3
"""Rate-limited OCI image fetch (linux/amd64) into per-image OCI layouts."""
import fcntl, json, os, pathlib, re, subprocess, sys, time
LOCK=pathlib.Path("/home/jay1an/coder/development/target/image-download.lock")
PROXY="http://10.0.0.180:7890"; ENV=dict(os.environ,https_proxy=PROXY,http_proxy=PROXY)

def token(repo):
    url="https://auth.docker.io/token?service=registry.docker.io&scope=repository:%s:pull"%repo
    out=subprocess.check_output(["curl","-sS","--max-time","30","--limit-rate","5000000",url],env=ENV)
    return json.loads(out)["token"]

def fetch(url,dst,size=None,had=False):
    for _ in range(4):
        tok=None
        args=["curl","-sS","-L","--max-time","7200","--limit-rate","5000000","--retry","2","-w","%{http_code}","-o",str(dst)]
        if had: args += ["-C","-"]
        args.append(url)
        try:
            status=subprocess.check_output(args,env=ENV,stderr=subprocess.DEVNULL).decode().strip()[-3:]
        except subprocess.CalledProcessError:
            status="000"
        if status in ("200","206"): return status
        if status in ("401","403"): continue
    return status

def main():
    outroot=pathlib.Path(sys.argv[1]); images=[line.strip() for line in pathlib.Path(sys.argv[2]).read_text().splitlines() if line.strip() and not line.startswith("#")]
    outroot.mkdir(parents=True,exist_ok=True); LOCK.mkdir(parents=True,exist_ok=True)
    with open(LOCK/"lock","a") as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise SystemExit("download lock busy")
        for ref in images:
            repo, tag = ref.rsplit(":",1); ns, name = repo.split("/",1)
            dest=outroot/(name.replace("/","_")+"_"+tag); dest.mkdir(exist_ok=True)
            print("START",ref,flush=True)
            tok=token(ns+"/"+name); hdr=("Authorization: Bearer "+tok,)
            def curl(url,path):
                nonlocal tok
                for _ in range(4):
                    args=["curl","-sS","-L","--fail","--max-time","3600","--limit-rate","5000000","--retry","2","-H","Authorization: Bearer "+tok,"-H","Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json","-o",str(path),url]
                    if path.exists() and path.stat().st_size>0: args += ["-C","-"]
                    r=subprocess.run(args,env=ENV,stderr=subprocess.PIPE,text=True)
                    if r.returncode==0: return
                    if "401" in (r.stderr or "") or "403" in (r.stderr or ""):
                        tok=token(ns+"/"+name); continue
                    raise SystemExit("download failed for %s: %s"%(url,r.stderr[-200:]))
                raise SystemExit("auth retry exhausted for %s"%url)
            reg="https://registry-1.docker.io/v2/%s/%s"%(ns,name)
            idx=dest/"index-manifest.json"; curl(reg+"/manifests/"+tag,idx)
            doc=json.loads(idx.read_text())
            if doc.get("manifests"):
                amd=next(m for m in doc["manifests"] if (m.get("platform") or {}).get("architecture")=="amd64" and (m.get("platform") or {}).get("os")=="linux")
                digest=amd["digest"]; man=dest/"manifest.json"; curl(reg+"/manifests/"+digest,man)
            else:
                man=idx; digest="unknown"
            manifest=json.loads(man.read_text())
            blobs=[(manifest["config"]["digest"],manifest["config"]["size"])]+[(l["digest"],l["size"]) for l in manifest["layers"]]
            for dg,size in blobs:
                path=dest/"blobs"/"sha256"/dg.split(":",1)[1]; path.parent.mkdir(parents=True,exist_ok=True)
                if path.exists() and path.stat().st_size==size: continue
                part=path.with_suffix(".part"); curl(reg+"/blobs/"+dg,part)
                if part.stat().st_size!=size: raise SystemExit("size mismatch "+dg)
                os.replace(part,path)
            (dest/"oci-layout").write_text('{"imageLayoutVersion":"1.0.0"}\n')
            (dest/"index.json").write_text(json.dumps({"schemaVersion":2,"manifests":[{"mediaType":manifest.get("mediaType","application/vnd.docker.distribution.manifest.v2+json"),"digest":digest,"size":man.stat().st_size,"annotations":{"org.opencontainers.image.ref.name":name+":"+tag}}]})+"\n")
            print("DONE",ref,flush=True)

if __name__=="__main__": sys.exit(main())
