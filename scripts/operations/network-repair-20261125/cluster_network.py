import json,os,pathlib,subprocess
os.environ['NO_PROXY']=os.environ.get('NO_PROXY','')+',lab-k8s-api,192.168.1.205';os.environ['no_proxy']=os.environ['NO_PROXY']
mapping={'10.0.0.179':'192.168.1.205','10.0.0.213':'192.168.1.210','10.0.0.110':'192.168.1.211','10.0.0.0/24':'192.168.1.0/24'}
log=[]
def kube(*args):return subprocess.check_output(['kubectl','--request-timeout=12s',*args],text=True)
def transform(x):
 if isinstance(x,str):
  for a,b in mapping.items():x=x.replace(a,b)
  return x
 if isinstance(x,list):return [transform(y) for y in x]
 if isinstance(x,dict):return {k:transform(v) for k,v in x.items()}
 return x
for kind in ['configmaps','deployments','statefulsets','daemonsets','networkpolicies']:
 data=json.loads(kube('get',kind,'-A','-o','json'))
 for x in data['items']:
  m=x['metadata'];ns=m['namespace'];name=m['name']
  if ns in ('lab-coder-pilot','lab-portal','lab-ssh') or ns.startswith('u-') or m.get('deletionTimestamp'):continue
  key='data' if kind=='configmaps' else 'spec'
  original=x.get(key,{})
  changed=transform(original)
  if changed==original:continue
  patch={'metadata':{'resourceVersion':m['resourceVersion']},key:changed}
  kube('-n',ns,'patch',kind,name,'--type=merge','-p',json.dumps(patch))
  log.append([kind,ns,name]);print('updated',kind,ns,name,flush=True)
try:
 data=json.loads(kube('-n','longhorn-system','get','backuptargets.longhorn.io','-o','json'))
 for x in data['items']:
  spec=transform(x['spec'])
  if spec!=x['spec']:
   kube('-n','longhorn-system','patch','backuptargets.longhorn.io',x['metadata']['name'],'--type=merge','-p',json.dumps({'metadata':{'resourceVersion':x['metadata']['resourceVersion']},'spec':spec}))
   log.append(['backuptargets.longhorn.io','longhorn-system',x['metadata']['name']]);print('updated backup target',flush=True)
except subprocess.CalledProcessError:raise
pathlib.Path('target/network-repair-20261125/cluster-patches.json').write_text(json.dumps(log,indent=2)+'\n')
