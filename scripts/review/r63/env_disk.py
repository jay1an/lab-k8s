"""Use a restricted pod and a new RWX claim to measure the pinned environment script."""
import argparse
import hashlib
import subprocess
from pathlib import Path
import sys

here=Path(__file__).resolve().parent
root=here.parents[2]
sys.path.insert(0,str(here.parent/'r60'))
import disk as d

images={
    'cpu':'lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737',
    'editor':'lab.local/workspace-cpu-vscode-web@sha256:8b4e536d0bf65ee5b567ea839a399e6426d71c6ba7483d5f9327fc740fe04bab',
    'torch':'lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed',
}
sha='4c2b6d65a43204daff9b6d519abd5bbe1a90c514168ad365fc6427d469edab4e'


def trial(node,flavor):
    image=images[flavor]
    digest=image.split('@')[1]
    source=(root/'deploy/workspace-images/student-env/student_env.py').read_bytes()
    d.check(hashlib.sha256(source).hexdigest()==sha,'unexpected env script')
    before=subprocess.check_output(['git','show','9513bac9b12e927618fce4ac35c5ef3f69d69eed:deploy/workspace-images/student-env/student_env.py'],cwd=root)
    d.check(hashlib.sha256(before).hexdigest()=='b09299473b611468139775f2eab330bf3890e92f73ebbefd514e71d35f709fe8','unexpected base')
    scripts={'student_env.py':source.decode(),'original.py':before.decode(),'bench.py':(here/'bench.py').read_text()}
    limits={'cpu':'1','memory':'2Gi','ephemeral-storage':'1Gi'}
    c=dict(name='bench',image=image,imagePullPolicy='Never',command=['python3','-IBu','/bench/bench.py',digest],
           env=[dict(name='HOME',value='/blank/bench'),dict(name='NVIDIA_VISIBLE_DEVICES',value='void')],
           securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,capabilities={'drop':['ALL']}),
           resources=dict(requests=limits,limits=limits),
           volumeMounts=[dict(name='blank',mountPath='/blank'),dict(name='tmp',mountPath='/tmp'),
                         dict(name='source',mountPath='/bench',readOnly=True)])
    spec=dict(nodeSelector={'lab.example/role':'compute','kubernetes.io/hostname':node},
              enableServiceLinks=False,automountServiceAccountToken=False,restartPolicy='Never',
              terminationGracePeriodSeconds=2,activeDeadlineSeconds=200,priorityClassName='lab-batch',
              securityContext=dict(runAsNonRoot=True,runAsUser=31105,runAsGroup=31105,fsGroup=31105,
                                   seccompProfile={'type':'RuntimeDefault'}),
              containers=[c],volumes=[dict(name='blank',persistentVolumeClaim=dict(claimName='blank')),
                                     dict(name='tmp',emptyDir={'sizeLimit':'768Mi'}),
                                     dict(name='source',configMap=dict(name='source'))])
    print(d.ns,flavor,node,digest,sha)
    with d.blank_volume('512Mi'):
        d.created('ConfigMap','source',data=scripts,immutable=True)
        meta=d.created('Pod','bench',spec)
        def done():
            pod=d.get('pod','bench')
            d.check(pod['metadata']['uid']==meta['uid'],'foreign workload')
            status=pod.get('status',{})
            for container in status.get('containerStatuses',[]):
                waiting=container.get('state',{}).get('waiting',{})
                d.check(not waiting or waiting.get('reason')=='ContainerCreating','startup '+str(waiting.get('reason')))
            return status if status.get('phase') in ('Succeeded','Failed') else None
        status=d.wait_until(done,220)
        log=d.k('-n',d.ns,'logs','bench')
        print(log)
        d.check(status['phase']=='Succeeded' and log.count('PASS fresh and reused')==2,'failed environment trial')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--node',choices=d.NODES,default=d.NODES[0])
    parser.add_argument('--image',choices=images,default='cpu')
    args=parser.parse_args()
    trial(args.node,args.image)
