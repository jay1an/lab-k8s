"""Start both offline images on each compute node inside an isolated temporary namespace."""
import sys
import time
from pathlib import Path
from contextlib import ExitStack
sys.path.insert(0,str(Path(__file__).resolve().parent))
import exchange_admission_trial as t

BOOT='lab.local/lab-exchange-bootstrap@sha256:71f4eeb52f9aaeb7e7d223cc4a91df000aeb2089c2aed56d266eb06e2859ee0d'
DAV='lab.local/lab-exchange-dav@sha256:041b5ec5e5b01a5aab0e0828541930a0f830d1896c3deb6e9bf855cd0b7149a3'


def main():
    failures=[]
    with ExitStack() as stack:
        ns=t.tag
        t.add(stack,'Namespace',ns,labels={'pod-security.kubernetes.io/enforce':'restricted'})
        t.add(stack,'NetworkPolicy','deny','networking.k8s.io/v1',ns,
              spec=dict(podSelector={},policyTypes=['Ingress','Egress']))
        for i in [1,2]:
            node='lab-t4-0'+str(i)
            containers=[]
            for name,image,args in [('bootstrap',BOOT,['--help']),('dav',DAV,['--help'])]:
                containers.append(dict(name=name,image=image,args=args,imagePullPolicy='Never',
                    securityContext=dict(allowPrivilegeEscalation=False,readOnlyRootFilesystem=True,
                                         capabilities=dict(drop=['ALL']))))
            t.add(stack,'Pod',node,ns=ns,spec=dict(nodeSelector={'kubernetes.io/hostname':node},
                automountServiceAccountToken=False,enableServiceLinks=False,restartPolicy='Never',
                activeDeadlineSeconds=90,terminationGracePeriodSeconds=1,
                securityContext=dict(runAsNonRoot=True,runAsUser=31011,runAsGroup=31011,
                                     seccompProfile=dict(type='RuntimeDefault')),containers=containers))
        for i in [1,2]:
            node='lab-t4-0'+str(i)
            for _ in range(45):
                pod=t.json.loads(t.kub('-n',ns,'get','pod',node,'-o','json'))
                statuses=pod['status'].get('containerStatuses',[])
                if len(statuses)==2 and all(
                    'terminated' in c['state'] or c['state'].get('waiting',{}).get('reason')
                    in ('CreateContainerError','ErrImageNeverPull','CreateContainerConfigError')
                    for c in statuses):
                    break
                time.sleep(1)
            t.check(pod['spec'].get('nodeName')==node and len(statuses)==2,'node or status')
            for c in statuses:
                state=c['state'].get('terminated',{})
                name=c['name']
                if 'exitCode' not in state:
                    failures.append((node,name))
                    print(node,name,c['state'])
                    continue
                log=t.kub('-n',ns,'logs',node,'-c',name).decode()
                print(node,name,state['exitCode'],log[:110])
                t.check((name=='bootstrap' and state['exitCode']==2 and 'eight bootstrap arguments required' in log)
                        or (name=='dav' and state['exitCode']==0 and 'expected-uid' in log),'unexpected entrypoint')
    t.check(not failures,'failed to start '+str(failures))
    print('PASS both exact cached entrypoints on both nodes, no network pulls')


if __name__=='__main__':
    main()
