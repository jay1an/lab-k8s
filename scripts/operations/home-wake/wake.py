"""Nudge stopped Longhorn share managers on a CSI ticket. Never issue a ticket."""
import json
import os
from pathlib import Path
import ssl
import threading
import time
import urllib.request
import urllib.parse

sa=Path('/var/run/secrets/kubernetes.io/serviceaccount')
base='https://'+os.environ['KUBERNETES_SERVICE_HOST']+':443/apis/longhorn.io/v1beta2/namespaces/longhorn-system/'
tls=ssl.create_default_context(cafile=str(sa/'ca.crt'))


def request(path,patch=None):
    headers={'Authorization':'Bearer '+(sa/'token').read_text().strip()}
    data=None
    if patch:
        headers['Content-Type']='application/json-patch+json'
        data=json.dumps(patch).encode()
    req=urllib.request.Request(base+path,data,headers,method='PATCH' if patch else 'GET')
    return urllib.request.urlopen(req,context=tls,timeout=75)


def nudge(name):
    path='sharemanagers/'+name
    with request(path) as resp:
        obj=json.load(resp)
    if obj['status']['state']!='stopped' or obj['metadata'].get('deletionTimestamp'):
        return False
    key='lab.example/home-wake'
    stamp=str(time.time_ns())
    patch=[dict(op='test',path='/metadata/resourceVersion',value=obj['metadata']['resourceVersion']),
           dict(op='test',path='/status/state',value='stopped')]
    if obj['metadata'].get('annotations') is None:
        patch.append(dict(op='add',path='/metadata/annotations',value={key:stamp}))
    else:
        patch.append(dict(op='add',path='/metadata/annotations/lab.example~1home-wake',value=stamp))
    with request(path,patch) as resp:
        print(name,'notified',resp.status,flush=True)
    return True


def watch(name):
    selector=urllib.parse.urlencode({'fieldSelector':'metadata.name='+name})
    last=None
    def handle(item):
        nonlocal last
        if item['metadata']['name']!=name or item['spec']['volume']!=name:
            raise ValueError('binding')
        active=any(t.get('type')=='csi-attacher' and t.get('nodeID') for t in
                   (item['spec'].get('attachmentTickets') or {}).values())
        if not active:
            last=None
        elif last is None or time.monotonic()-last>10:
            if nudge(name):
                last=time.monotonic()
    while True:
        try:
            path='volumeattachments?'+selector
            with request(path) as resp:
                items=json.load(resp)
            for item in items['items']:
                handle(item)
            print(name,'watching',flush=True)
            with request(path+'&watch=true&timeoutSeconds=55&resourceVersion='+items['metadata']['resourceVersion']) as resp:
                for line in resp:
                    event=json.loads(line)
                    if event['type']=='ERROR':
                        break
                    if event['type'] in ('ADDED','MODIFIED'):
                        handle(event['object'])
        except Exception as e:
            print(name,type(e).__name__,getattr(e,'code',''),flush=True)
            time.sleep(3)


for volume in os.environ['HOME_VOLUMES'].split(','):
    threading.Thread(target=watch,args=(volume,)).start()
