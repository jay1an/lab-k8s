"""Watch only the R44 QA restart. Never mutate the workload, volume or attachment."""
import argparse
import json
import subprocess
import time

ns='coder-u-5453e237-fd55-41db-9610-4eb255ae3283'
home='home-'+ns[8:].replace('-','')
name='lab-home-grace'
image='lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76'
clock=time.monotonic


def read(namespace,*args):
    cmd=['kubectl','--context=kubernetes-admin@lab-gpu-cloud','-n',namespace,'get',*args,'-o','json']
    return json.loads(subprocess.check_output(cmd,timeout=10) or b'{}')


def require(cond,message):
    if not cond:
        raise RuntimeError(message)


def run(scope,timeout,training=False):
    pvc=read(ns,'pvc',home)
    volume=pvc['spec']['volumeName']
    require(volume=='pvc-'+pvc['metadata']['uid'] and pvc['spec']['storageClassName']=='lab-home-longhorn','Home drift')
    before=clock()
    sessions=set()
    clients={}
    helpers=set()
    owners=set()
    seen=set()
    tasks=set()
    previous=None
    last_stop=None
    while clock()-before<timeout:
        pods=read(ns,'pods')['items']
        share=read('longhorn-system','pod','share-manager-'+volume,'--ignore-not-found')
        sm=share.get('metadata',{})
        manager=sm.get('uid','')
        active=[]
        running=[]
        helper=None
        for p in pods:
            m,s=p['metadata'],p['spec']
            if 'lab.example/workspace-id' in m.get('labels',{}):
                uid=m['uid']
                active.append(uid)
                if s.get('nodeName'):
                    clients[uid]=s['nodeName']
                if any(c['type']=='Ready' and c['status']=='True' for c in p['status'].get('conditions',[])):
                    require(manager and not sm.get('deletionTimestamp'),'missing live share')
                    sessions.add(manager)
                    seen.add(uid)
            elif m.get('labels',{}).get('lab.example/training-phase')=='train':
                require(training,'unexpected training activity in QA')
                uid=m['uid']
                if p['status']['phase']=='Running' and any(c['type']=='Ready' and c['status']=='True' for c in p['status'].get('conditions',[])):
                    require(manager and not sm.get('deletionTimestamp') and
                            sum(int(c['resources']['limits'].get('nvidia.com/gpu',0)) for c in s['containers'])==1,'unexpected training hardware')
                    tasks.add(uid)
                    running.append(uid)
                    clients[uid]=s['nodeName']
                    sessions.add(manager)
            elif m['name']==name:
                helper=p
        state='absent'
        if helper:
            m,s=helper['metadata'],helper['spec']
            parent,=m['ownerReferences']
            c,=s['containers']
            v,=s['volumes']
            require(parent['kind']=='Pod' and not parent.get('blockOwnerDeletion') and
                    v==dict(name='home',persistentVolumeClaim=dict(claimName=home,readOnly=True)) and
                    not c.get('volumeMounts') and not c.get('volumeDevices') and not c.get('env') and
                    not s.get('initContainers') and not s.get('ephemeralContainers') and not s['automountServiceAccountToken'] and
                    s['priority']==-10 and s['preemptionPolicy']=='Never' and
                    c['command']==['/usr/bin/sleep','2147483647'] and c['image']==image and
                    c['resources']['limits']==dict(cpu='100m',memory='128Mi',**{'ephemeral-storage':'1Mi'}) and
                    c['lifecycle']['preStop']['sleep']['seconds']==25,'untrusted helper or container access')
            state='closing' if m.get('deletionTimestamp') else helper['status']['phase']
            owner=parent['uid']
            if owner in clients:
                require(s['nodeSelector']['kubernetes.io/hostname']==clients[owner],'unexpected node')
            if state=='Running':
                helpers.add(m['uid'])
                owners.add(owner)
        sig=(tuple(sorted(x[:7] for x in active)),tuple(sorted(x[:7] for x in running)),state,manager[:7],bool(sm.get('deletionTimestamp')))
        if sig!=previous:
            print('elapsed',round(clock()-before,2),'workspaces, training, helper, share, closing',sig)
            previous=sig
        if len(seen)>=scope and not active and not running:
            if last_stop is None:
                last_stop=clock()
            if (not helper and not manager and
                    read('longhorn-system','sharemanager.longhorn.io',volume)['status']['state']=='stopped' and
                    read('longhorn-system','volume.longhorn.io',volume)['status']['state']=='detached'):
                print('final storage release after',round(clock()-last_stop,2),'seconds')
                require(len(sessions)==1 and owners and owners<=seen|tasks and len(seen)==scope,
                        'share session changed or missing helper')
                if training:
                    require(len(tasks)==1 and tasks<=owners,'training handoff not confirmed')
                    print('PASS running T4 job held the handoff between CPU sessions')
                print('PASS observed',len(seen),'ready clients,',len(helpers),'helpers, one share and natural release')
                return
        time.sleep(.7)
    raise TimeoutError('QA observation deadline')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--clients',type=int,choices=[1,2,3],default=2)
    parser.add_argument('--timeout',type=int,default=230)
    parser.add_argument('--training',action='store_true')
    a=parser.parse_args()
    run(a.clients,a.timeout,a.training)
