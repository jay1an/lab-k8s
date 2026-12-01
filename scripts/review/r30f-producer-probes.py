#!/usr/bin/env python3
"""Build actual W1 request fixtures and check its sender on two owned loopback origins."""
import argparse
import copy
import http.server
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import urllib.request
from unittest.mock import patch


OWNER = '11111111-1111-4111-8111-111111111111'
VOLUME = 'registered-pv'


class Client:
    def __init__(self, handle=VOLUME):
        self.handle = handle

    def get(self, kind, name, namespace=None):
        if kind == 'PersistentVolumeClaim':
            return {'metadata': {'name':name,'namespace':namespace,'uid':'claim-uid'}, 'spec':{'volumeName':VOLUME}}
        if kind == 'PersistentVolume':
            return {'metadata':{'name':name},'spec':{'claimRef':{'name':'claim','namespace':'coder-u-'+OWNER,'uid':'claim-uid'},
                'csi':{'driver':'driver.longhorn.io','volumeHandle':self.handle}}}
        if kind in ('Volume', 'volumes.longhorn.io'):
            return {'status':{'currentNodeID':'attach-node','state':'attached'}}
        if kind in ('Node', 'nodes.longhorn.io'):
            return {'status':{'diskStatus':{'disk-key':{'diskUUID':'disk-uuid','diskPath':'/data/longhorn'}}}}
        return None

    def list(self, kind, namespace=None):
        return {'items':[{'spec':{'volumeName':self.handle,'nodeID':'replica-node','diskID':'disk-uuid','diskPath':'/data/longhorn','failedAt':''}}]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(mode=0o700, parents=True, exist_ok=True)
    sys.path.insert(0, str(args.source/'services/lab-storage'))
    from lab_storage import observe
    spec = importlib.util.spec_from_file_location('w1_entry', args.source/'services/lab-storage/observe_once.py')
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    with tempfile.TemporaryDirectory() as temporary:
        run = Path(temporary)
        registry = run/'registry.json'
        registry.write_text(json.dumps({'version':1,'users':{OWNER:{'project_id':100000,
            'binding':{'namespace':'coder-u-'+OWNER,'claim':'claim','volume':VOLUME}}}}))
        registry.chmod(0o600)
        class Quota:
            def quota(self, project): return {'bytesUsed':0,'blocks':1024}
            def state(self): return {'accounting':True,'enforcement':True}
        class FailedQuota:
            def quota(self, project): raise RuntimeError('synthetic helper read failure')
            def state(self): return {'accounting':True,'enforcement':True}
        nfs_location = observe.NFSLocator(registry,'storage-node','/data').locate(OWNER)
        lh_location = observe.LonghornLocator(Client(),registry).locate(OWNER)
        fresh = observe.NFSQuotaObserver(registry,Quota(),run).sample(OWNER)
        failed = observe.NFSQuotaObserver(registry,FailedQuota(),run).sample(OWNER)
        nfs_args=argparse.Namespace(backend='nfs',registry=registry,helper='synthetic-helper',device='synthetic-device',
            mount=run,nfs_node='storage-node',nfs_root='/data')
        lh_args=argparse.Namespace(backend='longhorn',registry=registry,kubectl='synthetic-kubectl',timeout=2)
        with patch.object(entry,'load_quota',return_value=Quota()):
            nfs_doc=entry.build(nfs_args)[0]
        with patch.object(entry,'load_quota',return_value=FailedQuota()):
            failed_doc=entry.build(nfs_args)[0]
        with patch.object(entry,'KubectlClient',return_value=Client()):
            lh_doc=entry.build(lh_args)[0]
        with patch.object(entry,'KubectlClient',return_value=Client('different-longhorn-handle')):
            different_handle_doc=entry.build(lh_args)[0]
        location_only = copy.deepcopy(lh_doc)
        location_only.pop('usage',None)
        cases=[{'name':name,'kind':kind,'registered_volume':VOLUME,'document':document}
            for name,kind,document in [('nfs_fresh','nfs',nfs_doc),('longhorn_actual_producer','longhorn',lh_doc),
                ('nfs_failed_quota_valid_location','nfs',failed_doc),('location_only_receiver_positive','longhorn',location_only),
                ('different_handle_keeps_registered_volume','longhorn',different_handle_doc)]]
        (args.out/'producer-cases.json').write_text(json.dumps(cases,indent=2)+'\n')
        print(json.dumps({'producer_cases':len(cases),'file':str(args.out/'producer-cases.json')}))

        class Result:
            returncode=0
            stdout='{}'
            stderr=''
        with patch('subprocess.run',return_value=Result()) as command:
            entry.KubectlClient().get('Node','replica-node','longhorn-system')
        resource=command.call_args.args[0][2]
        resource_result={'test':'longhorn-node-command-is-crd','passed':resource=='nodes.longhorn.io','resource':resource}
        print(json.dumps(resource_result))
        (args.out/'node-resource-result.json').write_text(json.dumps(resource_result,indent=2)+'\n')

        received=[]
        class Target(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                received.append(bool(self.headers.get('Authorization')))
                self.send_response(200); self.end_headers()
            def log_message(self,*args): pass
        target=http.server.ThreadingHTTPServer(('127.0.0.1',0),Target)
        class Start(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length','0')))
                self.send_response(302)
                self.send_header('Location',f'http://127.0.0.1:{target.server_port}/unexpected')
                self.end_headers()
            def log_message(self,*args): pass
        start=http.server.ThreadingHTTPServer(('127.0.0.1',0),Start)
        threads=[threading.Thread(target=s.serve_forever,daemon=True) for s in (start,target)]
        for thread in threads: thread.start()
        token=run/'synthetic-token'
        token.write_text('synthetic-observer-credential')
        token.chmod(0o600)
        try:
            urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
            try:
                entry.send(f'http://127.0.0.1:{start.server_port}/observations',token,nfs_doc,'lab-storage-observer',2,0)
            except (Exception,SystemExit):
                pass
        finally:
            for server in (start,target): server.shutdown(); server.server_close()
            for thread in threads: thread.join(timeout=3)
        result={'test':'sender-rejects-cross-origin-redirect','passed':not received,
            'second_origin_requests':len(received),'credential_received':any(received)}
        (args.out/'sender-result.json').write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps(result))
        return 0 if result['passed'] and resource_result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
