import base64,json,os,subprocess,re,pathlib
os.environ['NO_PROXY']=os.environ.get('NO_PROXY','')+',lab-k8s-api';os.environ['no_proxy']=os.environ['NO_PROXY']
expected={'lab-control-01':'192.168.1.205','lab-t4-01':'192.168.1.210','lab-t4-02':'192.168.1.211'}
csrs=json.loads(subprocess.check_output(['kubectl','--request-timeout=8s','get','csr','-o','json']))['items'];verified=[]
for c in csrs:
 s=c['spec'];node=s.get('username','').removeprefix('system:node:')
 if s.get('signerName')!='kubernetes.io/kubelet-serving' or node not in expected or c.get('status',{}).get('conditions'):continue
 r=subprocess.run(['openssl','req','-noout','-verify','-subject','-nameopt','RFC2253','-text'],input=base64.b64decode(s['request']),capture_output=True,check=True)
 text=r.stdout.decode();subject=re.search(r'^subject=(.+)$',text,re.M).group(1).strip()
 assert subject in ('CN=system:node:'+node+',O=system:nodes','O=system:nodes,CN=system:node:'+node),subject
 assert re.findall(r'IP Address:([0-9.]+)',text)==[expected[node]],'wrong IP SAN'
 assert re.findall(r'DNS:([^,\s]+)',text)==[node],'wrong DNS SAN'
 assert 'URI:' not in text and 'email:' not in text
 assert {'digital signature','server auth'} <= set(s['usages']) <= {'digital signature','key encipherment','server auth'},s['usages']
 subprocess.run(['kubectl','--request-timeout=8s','certificate','approve',c['metadata']['name']],check=True)
 verified.append({'csr':c['metadata']['name'],'node':node,'ip':expected[node]})
pathlib.Path('target/network-repair-20261125/csr-approved.json').write_text(json.dumps(verified,indent=2)+'\n')
print('Verified and approved',len(verified),'node serving CSRs')
