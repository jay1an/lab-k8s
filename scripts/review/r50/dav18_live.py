"""Coordinator only. Read DAV object definitions without fetching Secret contents."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parents[1]/'operations'))
from exchange_ready import evidence,ns,b,sid,get
from exchange_volume import runtime

ex,_=evidence()
objects=[]
for kind in ['deployments','replicasets','pods']:
    obj,=get(kind,'-n',ns,'-l','lab.example/storage-id='+sid)['items']
    objects.append(dict(metadata={key:value for key,value in obj['metadata'].items()
                        if key in ('uid','name','namespace','labels','annotations','ownerReferences')},
                        spec=obj['spec']))
print('Live DAV node',objects[2]['spec'].get('nodeName'),flush=True)
with tempfile.NamedTemporaryFile(mode='w') as out:
    json.dump(dict(User=dict(user_id=b['coder_uuid'],namespace=ns,exchange=ex),
                   Image=runtime['DAV_IMAGE'],Objects=objects),out)
    out.flush()
    sys.exit(subprocess.call(['bash',here/'dav18.sh',*sys.argv[1:]],env=dict(os.environ,R50_LIVE_SAMPLE=out.name)))
