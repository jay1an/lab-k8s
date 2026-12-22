"""Isolated R57 acceptance. Keep joint04 assertions and use per-node OCI-derived state."""
import os
from pathlib import Path

base4 = Path(__file__).with_name("joint04.py").read_text()
exec(base4[:base4.index("exec(compile(src, 'joint04")])
start = src.index('import sys,os,json,pathlib')
end = src.index('""")', start)
src = src[:start] + '''import sys,os,json,pathlib,tarfile
assert not os.getenv("LAB_POLICY_DATABASE_URL") and not os.getenv("LAB_POLICY_PERSONAL_IMAGES_W3_TOKEN")
mode=os.environ.get("LAB_R57_CASE","all")
def state(ns):
    return pathlib.Path(__file__).parent/(pathlib.Path(os.environ["LAB_R57_NODE_CONFIG"]).name+"-"+ns)
if sys.argv[1]=="inspecti":
    ref,target,config=json.loads(state("k8s.io").read_text())
    status={"repoDigests":[ref]}
    if mode=="wrong-cri":
        status={"repoDigests":[ref+"-other"],"annotations":{"requested":ref}}
    if mode in ("config-id","tree","wrong-cri"): status["id"]=config
    if mode=="wrong-id": status["id"]="sha256:"+"0"*64
    print(json.dumps({"status":status}))
    sys.exit()
a=sys.argv[3:]
ns=sys.argv[2]
p=state(ns)
if a[:2]==["images","import"]:
    assert "--digests" in a and a[a.index("--base-name")+1]=="lab.local/personal"
    assert a[a.index("--platform")+1]=="linux/amd64"
    with tarfile.open(a[-1]) as t:
        target=json.load(t.extractfile("index.json"))["manifests"][0]
        manifest=json.load(t.extractfile("blobs/"+target["digest"].replace(":","/")))
        config=manifest["config"]["digest"]
        blob=json.load(t.extractfile("blobs/"+config.replace(":","/")))
        target["platform"]={k:blob[k] for k in ("architecture","os")}
    p.write_text(json.dumps(["lab.local/personal@"+target["digest"],target,config]))
elif a[:2] in (["images","list"],["images","ls"]):
    print("REF TYPE DIGEST SIZE PLATFORMS LABELS")
    if p.exists():
        ref,target,config=json.loads(p.read_text())
        digest=target["digest"]
        if mode=="wrong-target" and ns=="k8s.io":digest="sha256:"+"0"*64
        print(ref,target["mediaType"],digest,"1.0 KiB linux/amd64 -")
elif a[:2]==["images","inspect"]:
    if not p.exists():sys.exit(1)
    ref,target,config=json.loads(p.read_text())
    assert ref==a[-1]
    if mode=="wrong-target" and ns=="k8s.io":target["digest"]="sha256:"+"0"*64
    if mode=="tree":
        print(ref)
        print("└──",target["mediaType"],"@"+target["digest"],"(100 bytes)")
        print("    └── application/vnd.oci.image.config.v1+json @"+config)
    else:print(json.dumps({"target":target}))
elif a[0]=="run":
    assert json.loads(p.read_text())[0] in a
    if mode=="default-ns": assert ns!="k8s.io"
    print("R57_PROBE_JSON:"+json.dumps({"jupyter":True,"checks":{k:(mode!="cpu" or k not in ("gpu_driver","torch","cuda_compute")) for k in ("python","pip","shell","venv","coder_tini","gpu_driver","torch","cuda_compute")}}))
else:
    assert a[:2]==["containers","delete"]
''' + src[end:]
src=src.replace('"node_name":"test-node"', '"node_name":"test-node","w3_url":os.Getenv("LAB_R57_W3_URL"),"w3_token_file":os.Getenv("LAB_R57_W3_TOKEN_FILE")')
if os.getenv("QA_CASE")!="default-ns":
    src=src.replace('LAB_R57_PROBE_CONFIG=str(d/"cfg")','LAB_R57_PROBE_CONFIG=str(d/"probe")')
    src=src.replace(' runJob:=func',''' if err:=os.WriteFile(os.Getenv("LAB_R57_PROBE_CONFIG"),[]byte(strings.Replace(string(cfg),"{",`{"namespace":"lab-r57-probe",`,1)),0600);err!=nil{t.Fatal(err)}
 runJob:=func''')
if os.getenv("QA_CASE")=="wrong-id":
    src=src.replace('runJob("ready")','runJob("failed"); return')
exec(compile(src, 'joint05-composed', 'exec'))
