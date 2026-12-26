"""Single, disposable T4 Job at a time. No personal files, credentials, registry or network access."""
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import time

here=Path(__file__).resolve().parent
sys.path[:0]=[str(here),str(here.parents[1]/'operations')]
from job_check import image
import exchange_admission_trial as t

gpu='nvidia.com/gpu'
script=r'''
import os,sys,time
assert os.getuid()!=0 and not os.path.exists('/var/run/secrets/kubernetes.io/serviceaccount/token')
mode=sys.argv[1]
if mode=='oom':
    payload=bytearray(230*1024*1024)
    sys.exit(8)
import torch
torch.manual_seed(58)
assert torch.cuda.device_count()==1 and 'T4' in torch.cuda.get_device_name(0)
x=torch.randn((256,8),device='cuda')
y=(x[:,0:1]+x[:,1:2])*2.5
model=torch.nn.Linear(8,1).cuda()
trainer=torch.optim.SGD(model.parameters(),lr=0.1)
for i in range(24):
    loss=(model(x)-y).square().mean()
    if i==0:
        start=loss.item()
    trainer.zero_grad()
    loss.backward()
    trainer.step()
assert loss.item()<start/20
torch.save(model.state_dict(),'/tmp/result.pt')
assert torch.equal(torch.load('/tmp/result.pt',weights_only=True)['weight'],model.weight)
print('R58_T4',mode,'loss',round(start,5),round(loss.item(),5),'checkpoint verified',flush=True)
if mode=='error':
    sys.exit(17)
if mode in ('timeout','cancel'):
    time.sleep(180)
'''


def quota():
    q=json.loads(t.kub('-n',t.tag,'get','resourcequota','trial','-o','json'))['status']
    return int(q['used']['requests.'+gpu]) if q.get('used') else -1


def pods():
    return json.loads(t.kub('-n',t.tag,'get','pods','-o','json'))['items']


def arguments(mode):
    if mode != 'example':
        return [script, mode]
    # Keep local edits and student files out of this operator-only sample.
    source = 'services/lab-runtime/internal/training/examples/train.py'
    root = here.parents[2]
    example = subprocess.check_output(['git', 'show', 'HEAD:' + source], cwd=root, timeout=15)
    t.check((root / source).read_bytes() == example, 'uncommitted student example')
    print('Committed student example SHA-256', sha256(example).hexdigest())
    return [(here / 'check_guide_example.py').read_text(), example.decode()]


def test(scope,mode):
    # Do not compete for the last free card or preempt another workload.
    eligible={n['metadata']['name']:int(n['status']['allocatable'].get(gpu,0))
        for n in json.loads(t.kub('get','nodes','-o','json'))['items']
        if n['metadata']['labels'].get('lab.example/gpu-model')=='Tesla-T4'
        and not n['spec'].get('unschedulable') and any(z['type']=='Ready' and z['status']=='True' for z in n['status']['conditions'])}
    capacity=sum(eligible.values())
    scheduled=json.loads(t.kub('get','pods','-A','--field-selector','status.phase!=Failed,status.phase!=Succeeded','-o','json'))['items']
    used=sum(int(c.get('resources',{}).get('limits',{}).get(gpu,0)) for item in scheduled for c in item['spec']['containers'])
    t.check(capacity-used>=2,'insufficient idle T4 capacity')
    resources={'cpu':'1','memory':'160Mi' if mode=='oom' else '2Gi',gpu:'1','ephemeral-storage':'128Mi'}
    c=dict(name='train',image=image,imagePullPolicy='Never',command=['/opt/py313/bin/python','-I','-B','-c',*arguments(mode)],
        env=[dict(name='HOME',value='/tmp')],resources=dict(requests=resources,limits=resources),
        securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,capabilities=dict(drop=['ALL'])),
        volumeMounts=[dict(name='tmp',mountPath='/tmp')])
    ps=dict(automountServiceAccountToken=False,enableServiceLinks=False,restartPolicy='Never',
        priorityClassName=t.tag,terminationGracePeriodSeconds=3,runtimeClassName='lab-nvidia-workspace',
        nodeSelector={'lab.example/role':'compute','lab.example/pool':'gpu-standard','lab.example/gpu-model':'Tesla-T4'},
        securityContext=dict(runAsNonRoot=True,runAsUser=11002,runAsGroup=11002,seccompProfile=dict(type='RuntimeDefault')),
        volumes=[dict(name='tmp',emptyDir=dict(medium='Memory',sizeLimit='64Mi'))],containers=[c])
    spec=dict(parallelism=1,completions=1,backoffLimit=0,activeDeadlineSeconds=25 if mode=='timeout' else 95,
        ttlSecondsAfterFinished=90,template=dict(metadata=dict(labels={'app':'lab-trial'}),spec=ps))
    start=time.monotonic()
    job=t.add(scope,'Job','t4-'+mode,'batch/v1',t.tag,spec=spec)
    uid=job['metadata']['uid']
    raised=False
    while time.monotonic()-start<125:
        current=pods()
        t.check(len(current)<=1,'duplicate pod')
        if current:
            pod,=current
            t.check(pod['metadata']['ownerReferences'][0]['uid']==uid,'wrong parent')
            phase=pod['status']['phase']
            raised=raised or quota()==1
            if phase in ('Failed','Succeeded','Running'):
                logs=t.kub('-n',t.tag,'logs',pod['metadata']['name']).decode()
                if mode=='cancel' and phase=='Running' and 'R58_T4' in logs:
                    print('PASS cancel after training started')
                    break
                if phase in ('Failed','Succeeded'):
                    end=pod['status']['containerStatuses'][0]['state']['terminated']
                    exitcode=end['exitCode']
                    print(mode,'seconds',round(time.monotonic()-start,1),end['reason'],exitcode,logs[-330:])
                    success='R58_T4' in logs and 'checkpoint verified' in logs
                    if mode=='timeout':
                        live=json.loads(t.kub('-n',t.tag,'get','job',job['metadata']['name'],'-o','json'))
                        if not any(x.get('reason')=='DeadlineExceeded' for x in live['status'].get('conditions',[])):
                            time.sleep(1)
                            continue
                    t.check((mode=='success' and success and exitcode==0) or
                            (mode=='example' and exitcode==0 and 'Student example checkpoint verified' in logs) or
                            (mode=='error' and success and exitcode==17) or
                            (mode=='timeout' and success and exitcode!=0) or
                            (mode=='oom' and end['reason']=='OOMKilled'),'unexpected GPU outcome')
                    break
        time.sleep(1)
    else:
        print([e.get('reason') for e in json.loads(t.kub('-n',t.tag,'get','events','-o','json'))['items']][-10:])
        raise RuntimeError('job did not finish')
    t.check(raised,'GPU quota not observed')
    t.kub('-n',t.tag,'delete','job',job['metadata']['name'],'--cascade=foreground','--timeout=55s')
    for _ in range(36):
        if quota()==0 and not pods():
            return print('PASS',mode,'zero GPU and no Pod')
        time.sleep(1)
    raise RuntimeError('GPU release not confirmed')


if __name__=='__main__':
    example_only = sys.argv[1:] == ['--student-example']
    t.check((example_only or sys.argv[1:]==['--verify']) and
            t.kub('config','current-context').decode().strip()=='kubernetes-admin@lab-gpu-cloud','mode or cluster')
    with ExitStack() as scope:
        t.add(scope,'PriorityClass',t.tag,'scheduling.k8s.io/v1',value=-10,globalDefault=False,preemptionPolicy='Never')
        t.add(scope,'Namespace',t.tag,labels={'pod-security.kubernetes.io/enforce':'restricted'})
        print('temporary namespace',t.tag)
        t.add(scope,'NetworkPolicy','deny','networking.k8s.io/v1',t.tag,spec=dict(podSelector={},policyTypes=['Ingress','Egress']))
        t.add(scope,'ResourceQuota','trial',ns=t.tag,spec=dict(hard={'requests.'+gpu:'1','limits.'+gpu:'1','pods':'1'}))
        modes = ('example',) if example_only else ('success','error','cancel','timeout','oom')
        for mode in modes:
            test(scope,mode)
    print('PASS deleted isolated trial',t.tag)
