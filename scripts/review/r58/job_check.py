"""Server dry-run only. No job, pod, claim, or quota is created."""
import json
from pathlib import Path
import subprocess
import uuid

root = Path(__file__).resolve().parents[3]
image = 'lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed'


def candidate(home, uid):
    if type(uid) is not int or uid <= 0:
        raise ValueError('POSIX mapping missing')
    resources = {'cpu':'1', 'memory':'2Gi', 'nvidia.com/gpu':'1'}
    labels = {'app':'lab-training-check'}
    container = dict(name='train', image=image, imagePullPolicy='Never',
        command=['python3','-c','import torch; print((torch.tensor([1.], device="cuda")+1).item())'],
        resources=dict(requests={**resources,'ephemeral-storage':'128Mi'},
                       limits={**resources,'ephemeral-storage':'1Gi'}),
        securityContext=dict(allowPrivilegeEscalation=False, readOnlyRootFilesystem=True,
                             capabilities=dict(drop=['ALL'])),
        volumeMounts=[dict(name='home',mountPath='/home/dev',readOnly=True),
                      dict(name='scratch',mountPath='/tmp')])
    spec=dict(automountServiceAccountToken=False, restartPolicy='Never',
        nodeSelector={'lab.example/role':'compute','lab.example/pool':'gpu-standard',
                      'lab.example/gpu-model':'Tesla-T4'},
        securityContext=dict(runAsNonRoot=True,runAsUser=uid,runAsGroup=uid,
                             seccompProfile=dict(type='RuntimeDefault')),
        containers=[container],volumes=[
            dict(name='home',persistentVolumeClaim=dict(claimName=home,readOnly=True)),
            dict(name='scratch',emptyDir=dict(sizeLimit='512Mi'))])
    template=dict(metadata=dict(labels=labels),spec=spec)
    return dict(apiVersion='batch/v1',kind='Job',metadata=dict(generateName='r58-check-'),
        spec=dict(parallelism=1,completions=1,backoffLimit=0,activeDeadlineSeconds=600,
                  ttlSecondsAfterFinished=300,template=template))


def main():
    binding=json.loads((root/'target/r50-acceptance/binding.json').read_text())
    owner=str(uuid.UUID(binding['coder_uuid']))
    ns='coder-u-'+owner
    cmd=['kubectl','--context=kubernetes-admin@lab-gpu-cloud','-n',ns]
    def get(resource):
        return json.loads(subprocess.check_output(cmd+['get',resource,'-o','json'],timeout=20))
    home,=[p['metadata']['name'] for p in get('pvc')['items']
           if p['spec']['storageClassName']=='lab-home-longhorn' and p['status']['phase']=='Bound'
           and 'ReadWriteMany' in p['spec']['accessModes']]
    quota=get('resourcequota/lab-runtime-budget')['status']
    key='requests.nvidia.com/gpu'
    print('GPU namespace quota',quota['hard'].get(key),'in use',quota['used'].get(key))
    job=candidate(home,binding['posix_uid'])
    pod=dict(apiVersion='v1',kind='Pod',**job['spec']['template'])
    pod['metadata']={**pod['metadata'],'generateName':'r58-check-'}
    for obj in [job,pod]:
        proc=subprocess.run(cmd+['create','--dry-run=server','-o','name','-f','-'],
                            text=True,input=json.dumps(obj),capture_output=True,timeout=30)
        if proc.returncode==0:
            print(obj['kind'],'accepted in dry-run')
        elif 'only the Coder provisioner' in proc.stderr:
            print(obj['kind'],'blocked by runtime admission; quota not tested')
        elif obj['kind']=='Pod' and 'exceeded quota' in proc.stderr:
            print('Pod blocked by existing quota:',proc.stderr.split('exceeded quota:')[-1][:450])
        else:
            raise SystemExit(proc.stderr[:500])
    print('No resources created or changed.')


if __name__=='__main__':
    main()
