"""Run joint02 with actual W1 programs, stubbing only ctr. Disposable temporary PG and loopback only."""
from pathlib import Path
import os
src = Path(__file__).with_name('joint02.py').read_text()
start = src.index(" stub=d/'stub'")
end = src.index(" (d/'read')", start)
src = src[:start] + ''' stub=d/'ctr'
 stub.write_text("""#!/usr/bin/python3
import sys,os,json,pathlib
a=sys.argv[3:]
assert not os.getenv("LAB_POLICY_DATABASE_URL") and not os.getenv("LAB_POLICY_PERSONAL_IMAGES_W3_TOKEN")
mode=os.environ.get('LAB_R57_CASE','all')
if a[0]=='run':
    print('R57_PROBE_JSON:'+json.dumps({'jupyter':True,'checks':{k:(mode!='cpu' or k not in ('gpu_driver','torch')) for k in ('python','pip','shell','venv','coder_tini','jupyter','gpu_driver','torch')}}))
elif a[:2]==['images','inspect']:
    print(json.dumps({'target':{'digest':a[-1].split('@')[1]}}))
else:
    assert a[:2]==['images','import'] and pathlib.Path(a[-1]).is_file()
""")
 stub.chmod(0o700)
 import json
 runtime=P/'deploy/workspace-images/personal-runtime'
 '''.rstrip()+'\n'+src[end:]
if os.environ.get("QA_CASE") == "two":
    src=src.replace("='test-node'","='test-node,second-node'")
src=src.replace('LAB_R57_NODE_HELPER=str(stub),LAB_R57_PROBE_HELPER=str(stub)', 'LAB_R57_NODE_HELPER=str(runtime/"r57-node-helper"),LAB_R57_PROBE_HELPER=str(runtime/"r57-probe-helper"),LAB_R57_CASE=os.getenv("QA_CASE","all"),LAB_R57_NODE_CONFIG=str(d/"cfg"),LAB_R57_PROBE_CONFIG=str(d/"cfg"),LAB_R57_CTR=str(stub)')
src=src.replace('if os.Getenv("QA_PUBLIC")=="1" {listener=e.public.URL}', '''
 cfg,_:=json.Marshal(map[string]string{"w2_url":listener,"w2_token_file":os.Getenv("LAB_R57_W2_TOKEN_FILE"),"ctr":os.Getenv("LAB_R57_CTR"),"node_name":"test-node"})
 if err:=os.WriteFile(os.Getenv("LAB_R57_NODE_CONFIG"),cfg,0600); err!=nil {t.Fatal(err)}''')
exec(compile(src,'joint03-composed','exec'))
