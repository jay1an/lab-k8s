#!/usr/bin/env python3
"""Assemble an immutable release directory from verified inputs.

Explicit inputs: a clean source checkout at the frozen ref, an artifacts tree
(bin/, runtime-pack/, lab-storage/, portal html/identity config), and a new
output directory. Refuses to overwrite, verifies product trees equal the frozen
tag, writes manifest.json + SHA256SUMS and re-checks every hash.
"""
import argparse, hashlib, json, pathlib, subprocess, sys, time
PRODUCTS = ("services","web/lab-portal","contracts","scripts/storage","deploy/storage",
            "deploy/platform/new-pilot","deploy/platform/runtime","deploy/coder-candidate",
            "deploy/lab-runtime","deploy/coder-pilot/workspace","deploy/candidate-config",
            "deploy/lab-portal-candidate")
def sha(p): return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def tree(repo, ref, path=""):
    return subprocess.check_output(["git","-C",repo,"rev-parse",ref+(":"+path if path else "^{tree}")],text=True).strip()
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", required=True); ap.add_argument("--frozen-ref", required=True)
    ap.add_argument("--artifacts", required=True); ap.add_argument("--output", required=True)
    a=ap.parse_args()
    out=pathlib.Path(a.output)
    if out.exists(): raise SystemExit("output exists; releases are immutable")
    if subprocess.run(["git","-C",a.source,"status","--porcelain"],capture_output=True,text=True).stdout.strip():
        raise SystemExit("source checkout is dirty")
    src=subprocess.check_output(["git","-C",a.source,"rev-parse","HEAD"],text=True).strip()
    frozen=subprocess.check_output(["git","-C",a.source,"rev-parse",a.frozen_ref],text=True).strip()
    bad=[p for p in PRODUCTS if tree(a.source,src,p)!=tree(a.source,frozen,p)]
    if bad: raise SystemExit("product trees differ from frozen ref: "+",".join(bad))
    out.mkdir(parents=True,mode=0o700)
    for item in pathlib.Path(a.artifacts).iterdir():
        if item.name in ("SHA256SUMS","manifest.json"): continue
        target=out/item.name
        if item.is_dir(): subprocess.run(["cp","-a",str(item),str(target)],check=True)
        else: target.write_bytes(item.read_bytes())
    manifest={"version":1,"sourceRef":src,"frozenCodeRef":frozen,
              "sourceTree":tree(a.source,src),"frozenTree":tree(a.source,frozen),
              "platform":"linux/amd64","generatedAt":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=1)+"\n")
    lines=["%s  %s"%(sha(p),p.relative_to(out)) for p in sorted(out.rglob("*")) if p.is_file() and p.name!="SHA256SUMS"]
    (out/"SHA256SUMS").write_text("\n".join(lines)+"\n")
    bad=[n for d,n in (l.split("  ",1) for l in (out/"SHA256SUMS").read_text().splitlines()) if sha(out/n)!=d]
    if bad: raise SystemExit("checksum verification failed: "+",".join(bad))
    print(json.dumps({"output":str(out),"files":len(lines),"ok":True}))
    return 0
if __name__=="__main__": sys.exit(main())
