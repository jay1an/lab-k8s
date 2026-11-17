#!/usr/bin/env python3
"""Independent local manifest and real-Caddy/TLS checks; no cluster writes."""
import argparse
import copy
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import threading
import time

import yaml

from gateway_profile import render
from host_step import BLOCK, hosts_content


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", required=True, type=Path)
    a = ap.parse_args()
    out = a.bundle.resolve()
    results = []

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        results.append({"check": name, "passed": True})

    docs = [d for p in sorted((out / "manifests").glob("*.yaml")) for d in yaml.safe_load_all(p.read_text())]
    deployments = [d for d in docs if d["kind"] == "Deployment"]
    identities = {(d["kind"], d["metadata"].get("namespace"), d["metadata"]["name"]) for d in docs}
    check("no A0 storage/PG or runtime/admission objects", all(d["kind"] not in ("PersistentVolume", "PersistentVolumeClaim", "StatefulSet", "ValidatingWebhookConfiguration", "ValidatingAdmissionPolicy") for d in docs))
    check("exact six deployment documents, including Coder bootstrap/final alternatives", len(deployments) == 6 and len({(d['metadata']['namespace'], d['metadata']['name']) for d in deployments}) == 5)
    check("new namespaces exactly four", {d['metadata']['name'] for d in docs if d['kind'] == 'Namespace'} == {'lab-idp-candidate', 'lab-policy', 'lab-resources', 'lab-portal-candidate'})
    check("every application digest pinned", all("@sha256:" in c['image'] and len(c['image'].split('@sha256:')[1]) == 64 for d in deployments for c in d['spec']['template']['spec']['containers']))
    check("one replica and explicit control node placement", all(d['spec']['replicas'] == 1 and d['spec']['template']['spec']['nodeSelector'] == {'kubernetes.io/hostname':'lab-control-01'} for d in deployments))
    check("all applications non-root/readonly/no privilege escalation", all(d['spec']['template']['spec']['securityContext']['runAsNonRoot'] and c['securityContext']['readOnlyRootFilesystem'] and not c['securityContext']['allowPrivilegeEscalation'] for d in deployments for c in d['spec']['template']['spec']['containers']))
    services = [d for d in docs if d['kind'] == 'Service']
    check("no NodePort or public internal listener", all(d['spec']['type'] == 'ClusterIP' and all('nodePort' not in p for p in d['spec']['ports']) for d in services))
    resources = next(d for d in services if d['metadata']['name'] == 'lab-resources')
    check("resources port matches Policy 18710", resources['spec']['ports'][0]['port'] == 18710)
    roles = [d for d in docs if d['kind'] in ('Role','ClusterRole')]
    check("resources RBAC entirely read-only", all(set(r['verbs']) <= {'get', 'list'} for d in roles for r in d['rules']))
    check("no old telemetry namespace modifications", all(d['metadata'].get('namespace') != 'lab-coder-telemetry' for d in docs))
    secret_docs = list(yaml.safe_load_all((out / 'private/static-secrets.yaml').read_text()))
    secret_keys = {(d['metadata']['namespace'],d['metadata']['name']):set(d['stringData']) for d in secret_docs}
    pending = {('lab-policy','lab-policy-coder-read','token'),('lab-policy','lab-policy-bootstrap','admin_uuid')}
    used_pending = set()
    for d in deployments:
        ns = d['metadata']['namespace']
        p = d['spec']['template']['spec']
        for c in p['containers']:
            for e in c.get('env',[]):
                sr = e.get('valueFrom',{}).get('secretKeyRef')
                if sr:
                    triple=(ns,sr['name'],sr['key'])
                    if triple in pending:
                        used_pending.add(triple)
                    else:
                        assert sr['key'] in secret_keys[(ns,sr['name'])], triple
            for ef in c.get('envFrom',[]):
                assert ('ConfigMap',ns,ef['configMapRef']['name']) in identities
        for v in p.get('volumes',[]):
            if 'configMap' in v:
                assert ('ConfigMap',ns,v['configMap']['name']) in identities
            if 'persistentVolumeClaim' in v:
                assert ns == 'lab-coder-official' and v['persistentVolumeClaim']['claimName'] == 'lab-platform-runtime' and v['persistentVolumeClaim']['readOnly']
    check("all static Secret/ConfigMap/PVC references resolved; only two real bootstrap outputs pending", used_pending == pending)
    final = yaml.safe_load((out/'manifests/22-coder-oidc-only.yaml').read_text())['spec']['template']['spec']['containers'][0]['args']
    check("final Coder only OIDC/no signup/no GitHub", {'--disable-password-auth','--oidc-allow-signups=false','--external-auth-github-default-provider-enable=false','--oauth2-github-default-provider-enable=false'} <= set(final))
    cfg = yaml.safe_load((out/'cluster-inputs.yaml').read_text())
    check("no published templates, no fake identity or initial compute entitlement", not cfg['templates'] and all(i['coder_user_id'] is None and not any(i['quotas'].values()) for i in cfg['identities']))
    check("CA signer key not projected into any Pod", not any(v.get('secret',{}).get('secretName') == 'lab-idp-tls' for d in deployments for v in d['spec']['template']['spec'].get('volumes',[])))
    # Prefix-preserving hosts rollback with concurrent unrelated edits.
    initial='127.0.0.1 localhost\n'
    check("hosts rollback preserves unrelated additions", hosts_content(hosts_content(initial,True)+'10.1.2.3 other\n',False) == initial+'10.1.2.3 other\n')
    for bad in ('# BEGIN LAB-CANDIDATE-A1\n', '10.2.3.4 coder-candidate.lab.internal\n'):
        try:
            hosts_content(bad,True)
        except ValueError:
            pass
        else:
            raise AssertionError('hosts conflict must reject')
    check("hosts conflicting/edited entries rejected", True)
    # Real local Caddy: no inherited HOME changes, only this fixture's XDG dirs.
    qa=out/'evidence/gateway-local'
    qa.mkdir(mode=0o700)
    hits=[]

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.reply()
        def do_POST(self):
            self.reply()
        def reply(self):
            item={'upstream':self.server.tag,'path':self.path,'method':self.command,'cookie':self.headers.get('Cookie'),'csrf':self.headers.get('X-CSRF-Token'),'proto':self.headers.get('X-Forwarded-Proto')}
            hits.append(item)
            body=json.dumps(item).encode()
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.send_header('Set-Cookie','probe=opaque; HttpOnly; Secure; SameSite=Lax')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers();self.wfile.write(body)
        def log_message(self,*args):
            pass

    servers=[]
    process=None
    try:
        for tag in ('coder','portal','policy','keycloak'):
            server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.tag=tag
            threading.Thread(target=server.serve_forever,daemon=True).start();servers.append(server)
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        oldroutes=[{'match':[{'host':[h],'remote_ip':{'ranges':['10.0.0.0/24','10.0.0.179/32']}}], 'handle':[{'handler':'static_response','status_code':418}],'terminal':True} for h in ('portal.lab.internal','sso.lab.internal','coder.lab.internal')]
        oldroutes.append({'handle':[{'handler':'static_response','status_code':403}]})
        base={'admin':{'disabled':True},'apps':{'http':{'servers':{'private':{'listen':[f'127.0.0.1:{port}'],'routes':oldroutes,'tls_connection_policies':[{'default_sni':'coder.lab.internal'}],'automatic_https':{'disable':True}}}},'tls':{'certificates':{'load_files':[]}}}}
        raw=json.dumps(base).encode();plan=json.loads((out/'PLAN.json').read_text());plan['gateway_base_sha256']=hashlib.sha256(raw).hexdigest()
        pk=json.loads((out/'evidence/candidate-pki.json').read_text())
        config=render(raw,plan,pk['leaf_certificate'],pk['leaf_key_source'])
        check('additive render preserves all old routes and default SNI', config['apps']['http']['servers']['private']['routes'][:3]==oldroutes[:3] and config['apps']['http']['servers']['private']['routes'][-1]==oldroutes[-1] and config['apps']['http']['servers']['private']['tls_connection_policies']==base['apps']['http']['servers']['private']['tls_connection_policies'])
        # Only the private fixture substitutes listeners/upstreams/source ACLs.
        byname={s.tag:s for s in servers}
        for route in config['apps']['http']['servers']['private']['routes']:
            for m in route.get('match',[]):
                m['remote_ip']['ranges']=['127.0.0.1/32']
            for handler in route['handle']:
                if handler['handler']=='reverse_proxy':
                    ip=handler['upstreams'][0]['dial'].split(':')[0]
                    tag=next(k for k,v in plan['addresses'].items() if v==ip)
                    handler['upstreams'][0]['dial']=f'127.0.0.1:{byname[tag].server_port}'
        cp=qa/'caddy.json';cp.write_text(json.dumps(config));cp.chmod(0o600)
        binary='/home/jay1an/coder/snapshot-2026-11-13/server/coder-notebooks-edge.DnHrznwN/caddy'
        env={**os.environ,'XDG_DATA_HOME':str(qa/'data'),'XDG_CONFIG_HOME':str(qa/'config')}
        with (qa/'caddy.log').open('wb') as log:
            os.chmod(log.name,0o600)
            subprocess.run([binary,'validate','--config',str(cp)],env=env,stdout=log,stderr=log,check=True,timeout=15)
            process=subprocess.Popen([binary,'run','--config',str(cp)],env=env,stdout=log,stderr=log)
        context=ssl.create_default_context(cafile=str(out/'candidate-ca.crt'))

        def request(host,path,method='GET'):
            conn=http.client.HTTPSConnection('127.0.0.1',port,context=context,timeout=5)
            conn.sock=context.wrap_socket(socket.create_connection(('127.0.0.1',port),timeout=5),server_hostname=host)
            conn.request(method,path,headers={'Host':host,'Cookie':'probe=request','X-CSRF-Token':'opaque-csrf'})
            resp=conn.getresponse();body=resp.read();st=resp.status;headers=dict(resp.getheaders());conn.close()
            return st,body,headers

        for _ in range(50):
            try:
                request('coder-candidate.lab.internal','/healthz');break
            except (OSError,ssl.SSLError):
                if process.poll() is not None:
                    raise AssertionError('Caddy exited; inspect private fixture log')
                time.sleep(.1)
        cases=[('coder-candidate.lab.internal','/lab/','portal'),('coder-candidate.lab.internal','/lab/deep/link','portal'),('coder-candidate.lab.internal','/api/v2/lab/platform/me','policy'),('coder-candidate.lab.internal','/api/v2/lab/platformevil','coder'),('coder-candidate.lab.internal','/api/v2/users/me','coder'),('coder-candidate.lab.internal','/api/v2/users/first','coder'),('one.apps.coder-candidate.lab.internal','/','coder'),('idp-candidate.lab.internal','/realms/lab-candidate/.well-known/openid-configuration','keycloak'),('idp-candidate.lab.internal','/realms/lab-candidate/protocol/openid-connect/auth','keycloak'),('idp-candidate.lab.internal','/resources/test.css','keycloak')]
        for host,path,tag in cases:
            st,body,headers=request(host,path);d=json.loads(body)
            check('HTTPS route '+host+path,st==200 and d['upstream']==tag and d['path']==path and d['proto']=='https')
        st,body,headers=request('coder-candidate.lab.internal','/api/v2/lab/platform/me')
        check('Cookie/CSRF/Set-Cookie pass through without tokens injected',json.loads(body)['cookie']=='probe=request' and json.loads(body)['csrf']=='opaque-csrf' and headers['Set-Cookie']=='probe=opaque; HttpOnly; Secure; SameSite=Lax')
        for host,path,method in [('coder-candidate.lab.internal','/api/v2/users/first','POST'),('coder-candidate.lab.internal','/api/v2/users/login','POST'),('coder-candidate.lab.internal','/internal','GET'),('coder-candidate.lab.internal','/internal/tasks','GET'),('idp-candidate.lab.internal','/admin/realms','GET'),('idp-candidate.lab.internal','/realms/master/protocol/openid-connect/token','POST'),('idp-candidate.lab.internal','/metrics','GET')]:
            before=len(hits);st,body,_=request(host,path,method)
            check('denied before upstream '+method+' '+path,st==403 and len(hits)==before)
        bad=copy.deepcopy(plan);bad['gateway_base_sha256']='0'*64
        try:
            render(raw,bad,pk['leaf_certificate'],pk['leaf_key_source'])
        except ValueError:
            pass
        else:
            raise AssertionError('changed gateway config must reject')
        check('changed base rejected',True)
    finally:
        if process:
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
        for server in servers:
            server.shutdown();server.server_close()
    result={'passed':len(results),'failed':0,'checks':results,'cluster_write':False,'real_gateway_changed':False,'scope':'local manifests + actual Caddy TLS against local mock upstreams; CNI/live issuer/browser unverified'}
    (out/'evidence/profile-validation.json').write_text(json.dumps(result,indent=2)+'\n')
    (out/'evidence/profile-validation.json').chmod(0o600)
    print(json.dumps({k:v for k,v in result.items() if k!='checks'}))


if __name__=='__main__':
    main()
