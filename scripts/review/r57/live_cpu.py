"""Verify the prepared private CPU artifact via Kubernetes on both compute nodes.
Only temporary RAM storage, deny-all networking, no credentials or user mounts.
"""
from contextlib import ExitStack
import hashlib
import tarfile
import json
from pathlib import Path
import sys
import time
import uuid

root = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(root/'scripts/operations/r57'), str(root/'scripts/operations')]
import maintenance as m
import exchange_admission_trial as t

run = r"""
set -eu
mkdir -p "$HOME"
python3 -IB - <<'PYTHON'
import json, os, pathlib, subprocess, sys
tool = [sys.executable, '-IB', '/opt/lab-env/student_env.py', 'ensure']
def ensure():
    data=json.loads(subprocess.check_output(tool,text=True,timeout=55))
    assert data['jupyter'] and data['workspace_id']==os.environ['LAB_ENV_WORKSPACE_ID']
    return pathlib.Path(data['path']),data['reused']
env,used=ensure()
assert not used
python = str(env/'bin/python')
assert ' from '+str(env)+'/' in subprocess.check_output([python,'-m','pip','--version'],text=True)
kernel=json.loads((env/'share/jupyter/kernels/python3/kernel.json').read_text())
assert kernel['argv'][0]==python
from jupyter_client import KernelManager
os.environ['JUPYTER_PATH']=str(env/'share/jupyter')
km=KernelManager(kernel_name='python3')
assert km.kernel_spec.argv[0]==python
km.start_kernel()
try:
    client=km.client()
    client.start_channels()
    try:
        client.wait_for_ready(timeout=18)
        reply=client.execute_interactive('import sys; assert sys.executable=='+repr(python)+'; print(6*7)',timeout=15)
        assert reply['content']['status']=='ok'
    finally:
        client.stop_channels()
finally:
    km.shutdown_kernel(now=True)
assert ensure()==(env,True)
print('PASS fresh venv, pip, Jupyter kernel and student environment reuse')
PYTHON
"""


def inspect(node, pod, output):
    t.check(pod['spec']['nodeName']==node and pod['spec']['containers'][0]['image']==m.host.REF, 'wrong target')
    state,=pod['status']['containerStatuses']
    # CRI may report the index alias for this single-manifest OCI. Require
    # evidence from the approved bytes AND the live per-node alias set.
    allowed={m.host.CONFIG, m.host.PIN, m.host.REF}
    if state['imageID']=='lab.local/personal@'+m.host.INDEX:
        archive=root/'target/r57-live/cpu01/artifacts/blobs'/(m.host.PIN[7:]+'.oci')
        with tarfile.open(archive) as tf:
            raw=tf.extractfile('index.json').read(8192)
            t.check('sha256:'+hashlib.sha256(raw).hexdigest()==m.host.INDEX,'OCI index mismatch')
            item,=json.loads(raw)['manifests']
            t.check(item['digest']==m.host.PIN and item['platform']=={'architecture':'amd64','os':'linux'},'manifest mismatch')
            manifest=tf.extractfile('blobs/sha256/'+m.host.PIN[7:]).read(16384)
            t.check('sha256:'+hashlib.sha256(manifest).hexdigest()==m.host.PIN and
                    json.loads(manifest)['config']['digest']==m.host.CONFIG,'wrong config')
        images=json.loads(t.kub('get','node',node,'-o','json'))['status']['images']
        pair={state['imageID'],m.host.REF}
        t.check(sum(pair<=set(i['names']) for i in images)==1,'missing CRI alias pair')
        allowed.add('lab.local/personal@'+m.host.INDEX)
    t.check(state['imageID'] in allowed, 'unexpected runtime image identity '+state['imageID'])
    t.check(pod['status']['phase']=='Succeeded' and state['state']['terminated']['exitCode']==0,'container failed')
    line,=[row.removeprefix('R57_PROBE_JSON:') for row in output.splitlines() if row.startswith('R57_PROBE_JSON:')]
    data=json.loads(line)
    t.check(data['jupyter'] and all(data['checks'][key] for key in ('shell','python','pip','venv','coder_tini')), 'probe failed')
    t.check('PASS fresh venv' in output,'student environment incomplete')
    print('PASS',node,state['imageID'],'CPU, pip, Jupyter kernel, student environment reuse',flush=True)


def main():
    t.check(sys.argv[1:]==['--verify'],'use --verify for a temporary isolated pod on both T4 nodes')
    t.check(t.kub('config','current-context').decode().strip()=='kubernetes-admin@lab-gpu-cloud','wrong context')
    ns=t.tag
    with ExitStack() as stack:
        t.add(stack,'Namespace',ns,labels={'pod-security.kubernetes.io/enforce':'restricted'})
        print('temporary namespace',ns,flush=True)
        t.add(stack,'NetworkPolicy','deny','networking.k8s.io/v1',ns,spec=dict(podSelector={},policyTypes=['Ingress','Egress']))
        t.add(stack,'ConfigMap','student',ns=ns,immutable=True,
              data={'student_env.py':(root/'deploy/workspace-images/student-env/student_env.py').read_text()})
        for node in m.host.TARGETS:
            env={'HOME':'/tmp/home','LAB_ENV_WORKSPACE_ID':str(uuid.uuid4()),'LAB_ENV_IMAGE_DIGEST':m.host.PIN,
                 'PIP_NO_INDEX':'1','PIP_DISABLE_PIP_VERSION_CHECK':'1','PIP_CONFIG_FILE':'/dev/null'}
            c=dict(name='check',image=m.host.REF,imagePullPolicy='Never',command=['/bin/sh','-c',m.probe_source()+run],
                env=[dict(name=k,value=v) for k,v in env.items()],
                securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,capabilities=dict(drop=['ALL'])),
                resources=dict(requests=dict(cpu='250m',memory='128Mi'),limits=dict(cpu='1',memory='640Mi')),
                volumeMounts=[dict(name='tmp',mountPath='/tmp'),dict(name='student',mountPath='/opt/lab-env',readOnly=True)])
            t.add(stack,'Pod',node,ns=ns,spec=dict(nodeSelector={'kubernetes.io/hostname':node},containers=[c],
                securityContext=dict(runAsNonRoot=True,runAsUser=1000,runAsGroup=1000,seccompProfile=dict(type='RuntimeDefault')),
                automountServiceAccountToken=False,enableServiceLinks=False,restartPolicy='Never',activeDeadlineSeconds=125,
                terminationGracePeriodSeconds=2,volumes=[dict(name='tmp',emptyDir=dict(medium='Memory',sizeLimit='256Mi')),
                                                        dict(name='student',configMap=dict(name='student'))]))
        for node in m.host.TARGETS:
            for _ in range(70):
                pod=json.loads(t.kub('-n',ns,'get','pod',node,'-o','json'))
                if pod['status']['phase'] in ('Succeeded','Failed'):
                    break
                time.sleep(2)
            t.check(pod['status']['phase'] in ('Succeeded','Failed'),'probe did not finish')
            output=t.kub('-n',ns,'logs',node).decode()
            if pod['status']['phase']!='Succeeded':
                print(output[-850:])
            inspect(node,pod,output)
    print('PASS removed trial namespace',ns)


if __name__=='__main__':
    main()
