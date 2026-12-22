"""Disposable joint03 overlay with two node configs and cold-cache diagnostics."""
import os
from pathlib import Path
base = Path(__file__).with_name('joint03.py').read_text()
exec(base[:base.index('exec(compile')])
src = src.replace("if a[0]=='run':", """if sys.argv[1]=='inspecti':
    ref=sys.argv[-1]
    status={'repoDigests':[ref]}
    if mode=='wrong-cri':
        status={'repoDigests':['lab.local/personal@sha256:'+'0'*64],'annotations':{'requested':ref}}
    print(json.dumps({'status':status}))
    sys.exit()
if a[:2]==['images','import'] and mode=='cold':
    import tarfile
    with tarfile.open(a[-1]) as t:
        descriptor=json.load(t.extractfile('index.json'))['manifests'][0]
    if not descriptor.get('annotations') and len(a)==3:
        pathlib.Path(__file__).with_name('unnamed').touch()
if a[:2]==['images','tag']:
    pathlib.Path(__file__).with_name('unnamed').unlink(missing_ok=True)
    sys.exit()
if a[0]=='run' and pathlib.Path(__file__).with_name('unnamed').exists():
    sys.exit('unnamed OCI and default import cannot provide personal reference')
if a[:2]==['images','inspect'] and mode=='wrong-target':
    print(json.dumps({'target':{'digest':'sha256:'+'0'*64}}))
    sys.exit()
if a[0]=='run':""")
src = src.replace('"ctr":os.Getenv', '"crictl":os.Getenv("LAB_R57_CTR"),"ctr":os.Getenv')
if os.getenv("QA_CASE") == "two":
    src=src.replace(" job=d/'worker'", """ import json
 runtime=P/'deploy/workspace-images/personal-runtime'
 other=d/'other'
 other.write_text('#!/bin/sh'+chr(10)+'export LAB_R57_NODE_CONFIG="${LAB_R57_NODE_CONFIG}2"'+chr(10)+'exec "' +str(runtime/'r57-node-helper')+'" "$@"'+chr(10))
 other.chmod(0o700)
 (d/'mapping').write_text(json.dumps({'test-node':str(runtime/'r57-node-helper'),'second-node':str(other)}))
 os.environ['LAB_R57_NODE_HELPERS']=str(d/'mapping')
 job=d/'worker'""")
    src=src.replace(' runJob:=func', ''' if err:=os.WriteFile(os.Getenv("LAB_R57_NODE_CONFIG")+"2",[]byte(strings.ReplaceAll(string(cfg),"test-node","second-node")),0600);err!=nil{t.Fatal(err)}
 runJob:=func''')
if os.getenv("QA_CASE") in ("wrong-cri", "wrong-target"):
    src = src.replace('runJob("ready")', 'runJob("failed"); return')
exec(compile(src, 'joint04-composed', 'exec'))
