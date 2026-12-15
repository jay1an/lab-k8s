"""Check a disposable copy of the current portal. No service selectors or ingress changes."""
import argparse
import hashlib
import http.client
import json
from pathlib import Path
import re
import runpy
import secrets
import selectors
import subprocess

stage=runpy.run_path(str(Path(__file__).with_name('stage.py')))
require=stage['require']
ns='lab-portal-candidate'
k=['kubectl','-n',ns]


def fetch(port,path,host='127.0.0.1'):
    client=http.client.HTTPConnection(host,port,timeout=6)
    try:
        client.request('GET',path,headers={'Host':'coder.lab.apple1ab.site'})
        response=client.getresponse()
        require(response.status==200,'unexpected HTTP response '+str(response.status))
        return response.read()
    finally:
        client.close()


def probe(node):
    stage['preflight']()
    name='portal-check-'+secrets.token_hex(5)
    spec=json.loads(stage['out'](k+['get','deploy',ns,'-o','json']))['spec']['template']['spec']
    require(len(spec['containers'])==1 and spec['containers'][0]['image']==stage['images'][ns]
            and not spec.get('initContainers') and all('emptyDir' in v or
            v.get('configMap',{}).get('name')=='lab-portal-identity' for v in spec['volumes']),
            'portal template changed')
    labels={'lab.example/check':name}
    services=json.loads(stage['out'](k+['get','services','-o','json']))['items']
    for service in services:
        match=service['spec'].get('selector')
        require(not match or not match.items()<=labels.items(),'probe could receive production traffic')
    spec.update(nodeSelector={'kubernetes.io/hostname':node},restartPolicy='Never',activeDeadlineSeconds=180,
                enableServiceLinks=False,automountServiceAccountToken=False,terminationGracePeriodSeconds=2)
    if node=='lab-control-02':
        spec['tolerations']=[{'key':'node.kubernetes.io/unschedulable','operator':'Exists','effect':'NoSchedule'},
                             {'key':'lab.example/reserved','value':'pending','effect':'NoSchedule'}]
    spec['containers'][0]['imagePullPolicy']='Never'
    pod={'apiVersion':'v1','kind':'Pod','metadata':{'name':name,'labels':labels},'spec':spec}
    policy={'apiVersion':'networking.k8s.io/v1','kind':'NetworkPolicy','metadata':{'name':name},
            'spec':{'podSelector':{'matchLabels':labels},'policyTypes':['Ingress','Egress'],'ingress':[],'egress':[]}}
    policy['spec']['ingress']=[{'from':[{'ipBlock':{'cidr':'192.168.1.205/32'}},{'ipBlock':{'cidr':'172.20.242.0/32'}}],
                              'ports':[{'port':8080,'protocol':'TCP'}]}]
    svc={'apiVersion':'v1','kind':'Service','metadata':{'name':name},
         'spec':{'selector':labels,'ports':[{'port':8080,'targetPort':8080}]}}
    created=False
    created_svc=False
    stage['out'](k+['create','-f','-'],input=json.dumps(policy))
    try:
        stage['out'](k+['create','-f','-'],input=json.dumps(pod))
        created=True
        stage['out'](k+['wait','--for=condition=Ready','pod/'+name,'--timeout=70s'])
        require(stage['out'](k+['get','pod',name,'-o','jsonpath={.spec.nodeName}'])==node,'wrong node')
        cluster_ip=stage['out'](k+['create','-f','-','-o','jsonpath={.spec.clusterIP}'],input=json.dumps(svc))
        created_svc=True
        with subprocess.Popen(k+['port-forward','--address=127.0.0.1','pod/'+name,':8080'],
                              stdout=subprocess.PIPE,text=True) as fw:
            try:
                with selectors.DefaultSelector() as events:
                    events.register(fw.stdout,selectors.EVENT_READ)
                    require(events.select(15),'port forward timeout')
                    port=int(re.search(r'127[.]0[.]0[.]1:(\d+)',fw.stdout.readline())[1])
                fetch(port,'/healthz')
                index=fetch(port,'/lab/')
                js=re.search(rb'src="(/lab/assets/[^"]+[.]js)"',index)
                require(js,'no portal script')
                body=fetch(port,js[1].decode())
                require(len(body)>10000,'missing JS')
                print('PASS',node,'health, /lab/, JS SHA256',hashlib.sha256(body).hexdigest(),flush=True)
            finally:
                fw.terminate()
        import time
        time.sleep(2)
        require(fetch(8080,'/lab/',cluster_ip)==index,'service mismatch')
        require(fetch(8080,js[1].decode(),cluster_ip)==body,'JS mismatch')
        print('PASS 01 over ClusterIP with 01 LAN and tunnel IPs')
    finally:
        if created_svc:
            stage['out'](k+['delete','service',name,'--ignore-not-found'])
        if created:
            stage['out'](k+['delete','pod',name,'--ignore-not-found','--timeout=60s'])
        stage['out'](k+['delete','networkpolicy',name,'--ignore-not-found'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('node',choices=['lab-control-01','lab-control-02'])
    probe(parser.parse_args().node)
