#!/usr/bin/env python3
"""Rebuild the complete W1 release package from verified artifacts.

Inputs: a clean source checkout at the frozen ref, the verified R9 artifacts
(bin/, runtime-pack/, lab-storage/, portal html/identity), and a new output dir.
The program regenerates storage dependencies/wrapper, four image contexts,
identity ConfigMap/patch, README and the full manifest, then verifies all hashes.
"""
import argparse, hashlib, json, pathlib, re, subprocess, sys, time

PRODUCTS=("services","web/lab-portal","contracts","scripts/storage","deploy/storage",
 "deploy/platform/new-pilot","deploy/platform/runtime","deploy/coder-candidate",
 "deploy/lab-runtime","deploy/coder-pilot/workspace","deploy/candidate-config","deploy/lab-portal-candidate")
FROZEN_NGINX="deploy/lab-portal-candidate/nginx.conf"

def sha(p): return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def git(repo,*a): return subprocess.check_output(["git","-C",repo,*a],text=True).strip()

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source",required=True); ap.add_argument("--frozen-ref",required=True)
    ap.add_argument("--artifacts",required=True); ap.add_argument("--output",required=True)
    a=ap.parse_args()
    out=pathlib.Path(a.output).resolve()
    if out.exists(): raise SystemExit("output exists; releases are immutable")
    if git(a.source,"status","--porcelain"): raise SystemExit("source checkout is dirty")
    frozen=git(a.source,"rev-parse",a.frozen_ref)
    src=git(a.source,"rev-parse","HEAD")
    for p in PRODUCTS:
        if git(a.source,"rev-parse",src+":"+p)!=git(a.source,"rev-parse",frozen+":"+p):
            raise SystemExit("product tree differs from frozen ref: "+p)
    art=pathlib.Path(a.artifacts)
    base=json.loads((art/"manifest.json").read_text())
    out.mkdir(parents=True,mode=0o700)
    def copy(srcp,dstp):
        dstp.parent.mkdir(parents=True,exist_ok=True)
        if pathlib.Path(srcp).is_dir(): subprocess.run(["cp","-a",str(srcp),str(dstp)],check=True)
        else: dstp.write_bytes(pathlib.Path(srcp).read_bytes())
    for name in ("bin","runtime-pack","mirror","portal-html","portal-identity-config.json","identity-export"):
        copy(art/name,out/name)
    copy(pathlib.Path(a.source)/"scripts/storage",out/"scripts/storage")
    copy(pathlib.Path(a.source)/"services/lab-storage/lab_storage",out/"lab-storage/lab_storage")
    copy(pathlib.Path(a.source)/"services/lab-storage/lab-storagectl",out/"lab-storage/lab-storagectl")
    wrapper=out/"lab-storage/run-storagectl"
    wrapper.write_text("""#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
export LAB_STORAGE_REPO="$ROOT"
exec python3 "$ROOT/lab-storage/lab-storagectl" "$@"
""")
    wrapper.chmod(0o755)
    for svc in ("lab-policy","lab-runtime","lab-resources"):
        d=out/"contexts"/svc; d.mkdir(parents=True,exist_ok=True)
        copy(out/"bin"/svc,d/svc)
        (d/"Dockerfile").write_text("""FROM public.ecr.aws/docker/library/postgres@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42
COPY %s /usr/local/bin/%s
RUN chmod 0755 /usr/local/bin/%s && install -d -o 65532 -g 65532 /var/lib/%s
USER 65532:65532
WORKDIR /var/lib/%s
ENTRYPOINT ["/usr/local/bin/%s"]
""" % (svc,svc,svc,svc,svc,svc))
    nginx=subprocess.check_output(["git","-C",a.source,"show",frozen+":"+FROZEN_NGINX])
    expected_nginx=json.loads((out/"portal-html/build-metadata.json").read_text())["inputs"]["nginx_conf_sha256"]
    if hashlib.sha256(nginx).hexdigest()!=expected_nginx:
        raise SystemExit("frozen nginx.conf does not match the verified HTML metadata")
    cd=out/"contexts/lab-portal"; cd.mkdir(parents=True,exist_ok=True)
    copy(out/"portal-html",cd/"html"); (cd/"nginx.conf").write_bytes(nginx)
    (cd/"Dockerfile").write_text("""FROM docker.io/library/nginx:1.27-alpine
COPY nginx.conf /usr/share/nginx/nginx.conf
COPY html/ /usr/share/nginx/html/
RUN chmod -R a+rX /usr/share/nginx/html
USER 101:101
EXPOSE 8080
CMD ["nginx","-p","/usr/share/nginx/","-g","daemon off;","-c","/usr/share/nginx/nginx.conf"]
""")
    identity=json.loads((out/"portal-identity-config.json").read_text())
    dep=out/"deploy"; dep.mkdir(exist_ok=True)
    (dep/"portal-identity.yaml").write_text(json.dumps({"apiVersion":"v1","kind":"ConfigMap",
      "metadata":{"name":"lab-portal-identity","namespace":"lab-portal-candidate"},
      "data":{"identity-config.json":json.dumps(identity,sort_keys=True)+"\n"}},indent=1)+"\n")
    (dep/"portal-identity.patch.yaml").write_text(json.dumps({"apiVersion":"apps/v1","kind":"Deployment",
      "metadata":{"name":"lab-portal-candidate","namespace":"lab-portal-candidate"},
      "spec":{"template":{"spec":{"volumes":[{"name":"portal-identity","configMap":{"name":"lab-portal-identity"}}],
      "containers":[{"name":"portal","volumeMounts":[{"name":"portal-identity",
      "mountPath":"/usr/share/nginx/html/identity-config.json","subPath":"identity-config.json","readOnly":True}]}]}}}},indent=1)+"\n")
    readme="""# W1 release package

Frozen products %s; packaging ref %s. Images are not built; digests are null.

## Verify

```sh
sha256sum -c SHA256SUMS
```

## Rebuild

```sh
python3 tools/package-release.py --source <clean checkout> \\
  --frozen-ref %s --artifacts <verified artifacts> --output <new dir>
```

## Image build/import (joint)

```sh
buildah bud --arch amd64 -t registry.lab.internal/lab-policy:r9e contexts/lab-policy
buildah bud --arch amd64 -t registry.lab.internal/lab-runtime:r9e contexts/lab-runtime
buildah bud --arch amd64 -t registry.lab.internal/lab-resources:r9e contexts/lab-resources
buildah bud --arch amd64 -t registry.lab.internal/lab-portal:r9e contexts/lab-portal
```

Imports/pushes and DNS/TLS/Secret/UUID work remain joint steps; no real digests exist.
""" % (frozen,src,frozen)
    (out/"README.md").write_text(readme)
    tool=out/"tools"; tool.mkdir(exist_ok=True)
    copy(pathlib.Path(a.source)/"deploy/platform/release/package-release.py",tool/"package-release.py")
    tool.joinpath("package-release.py").chmod(0o755)
    components=[]
    for name in ("lab-policy","lab-runtime","lab-resources"):
        components.append({"name":name,"binary":"bin/"+name,"sha256":sha(out/"bin"/name),"imageDigest":None,
          "buildContext":"contexts/"+name,"dockerfile":"contexts/"+name+"/Dockerfile",
          "buildCommand":"buildah bud --arch amd64 -t registry.lab.internal/%s:r9e contexts/%s"%(name,name)})
    components.append({"name":"lab-policy-helper","binary":"bin/lab-policy-helper",
      "sha256":sha(out/"bin/lab-policy-helper"),"imageDigest":None,
      "buildContext":"contexts/lab-policy","dockerfile":"contexts/lab-policy/Dockerfile",
      "buildCommand":"buildah bud --arch amd64 -t registry.lab.internal/lab-policy:r9e contexts/lab-policy"})
    components.append({"name":"lab-storage","entrypoint":"lab-storage/run-storagectl","imageDigest":None,
      "source":"services/lab-storage"})
    manifest={"version":1,"sourceRef":base["sourceRef"],"frozenCodeRef":frozen,
      "sourceTree":base["sourceTree"],"frozenTree":git(a.source,"rev-parse",frozen+"^{tree}"),
      "packagingRef":src,"platform":"linux/amd64","generatedAt":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),
      "toolchain":base.get("toolchain"),"components":components,
      "runtimePack":{"path":"runtime-pack","verify":True,"imageDigest":None},
      "portal":{"html":"contexts/lab-portal/html","identityConfig":"portal-identity-config.json",
        "identityDelivery":{"configMapManifest":"deploy/portal-identity.yaml","deploymentPatch":"deploy/portal-identity.patch.yaml"},
        "buildContext":"contexts/lab-portal","dockerfile":"contexts/lab-portal/Dockerfile",
        "buildCommand":"buildah bud --arch amd64 -t registry.lab.internal/lab-portal:r9e contexts/lab-portal",
        "imageDigest":None,"packageReleased":True},
      "operatorSteps":"README.md","packager":"tools/package-release.py",
      "images":{"built":False,"digests":None},
      "productTrees":{p:git(a.source,"rev-parse",frozen+":"+p) for p in PRODUCTS},
      "blocked":["image build/import","Keycloak tag/digest","quota-helper C build","real UUID/UID/project/Secret"]}
    (out/"manifest.json").write_text(json.dumps(manifest,indent=1)+"\n")
    lines=["%s  %s"%(sha(p),p.relative_to(out)) for p in sorted(out.rglob("*")) if p.is_file() and p.name!="SHA256SUMS"]
    (out/"SHA256SUMS").write_text("\n".join(lines)+"\n")
    bad=[n for d,n in (l.split("  ",1) for l in (out/"SHA256SUMS").read_text().splitlines()) if sha(out/n)!=d]
    if bad: raise SystemExit("checksum mismatch: "+",".join(bad))
    print(json.dumps({"output":str(out),"files":len(lines),"ok":True}))
    return 0
if __name__=="__main__": sys.exit(main())
