"""Move only approved workloads using exact node selectors, preserving stable Services."""
import json,subprocess,sys,time,hashlib,urllib.request,runpy
from pathlib import Path

stage=runpy.run_path(str(Path(__file__).with_name('stage.py')))
old='lab-control-01'
new='lab-control-02'
apps={'portal':('lab-portal-candidate','lab-portal-candidate',8080),
      'resources':('lab-resources','lab-resources',None),
      'policy':('lab-policy','lab-policy',8099),
      'idp':('lab-idp-candidate','keycloak',8080),
      'coder':('lab-coder-official','coder',3000)}
tol=[{'key':'node.kubernetes.io/unschedulable','operator':'Exists','effect':'NoSchedule'},
     {'key':'lab.example/reserved','operator':'Equal','value':'pending','effect':'NoSchedule'}]
original=[{'effect':'NoSchedule','key':'node-role.kubernetes.io/control-plane','operator':'Exists'}]


def k(ns,*args,stdin=None):
    return subprocess.check_output(['kubectl','-n',ns,*args],input=stdin,text=True,timeout=220).strip()


def get(ns,kind,name):
    return json.loads(k(ns,'get',kind,name,'-o','json'))


def placement(target):
    return {'nodeSelector':{'kubernetes.io/hostname':target},'tolerations':tol if target==new else original}


def policy(app):
    ns,name,port=apps[app]
    if not port:
        return
    addr=get(ns,'node',old)['metadata']['annotations']['projectcalico.org/IPv4VXLANTunnelAddr']
    stage['require'](addr=='172.20.242.0','gateway tunnel changed')
    sel=get(ns,'deploy',name)['spec']['selector']
    spec={'podSelector':sel,'policyTypes':['Ingress'],'ingress':[{'from':[{'ipBlock':{'cidr':addr+'/32'}}],
          'ports':[{'protocol':'TCP','port':port}]}]}
    obj={'apiVersion':'networking.k8s.io/v1','kind':'NetworkPolicy',
         'metadata':{'name':'gateway-01-tunnel'},'spec':spec}
    existing=k(ns,'get','networkpolicy','gateway-01-tunnel','--ignore-not-found','-o','json')
    if not existing:
        k(ns,'create','-f','-',stdin=json.dumps(obj))
    stage['require'](get(ns,'networkpolicy','gateway-01-tunnel')['spec']==spec,'unexpected policy')


def patch(ns,kind,name,doc,dry=False):
    args=['patch',kind,name,'--type=merge','-p',json.dumps(doc)]
    if dry:
        args+=['--dry-run=server']
    print(k(ns,*args),flush=True)


def portal_health():
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for path in ('/lab/','/lab/assets/index-DF2e_bNH.js'):
        with opener.open('https://coder.lab.apple1ab.site'+path,timeout=6) as response:
            data=response.read()
            stage['require'](response.status==200 and (b'index-DF2e_bNH.js' in data if path=='/lab/' else
                hashlib.sha256(data).hexdigest()=='7778b579121c9f0d7fcddb37d4b95cdf75b958ec7bf27340b291ede41041b27d'),'portal mismatch')


def rolling(app):
    ns,name,_=apps[app]
    d=get(ns,'deploy',name)
    spec=d['spec']
    pod=spec['template']['spec']
    stage['require'](spec['replicas']==1 and spec['strategy']['type']=='RollingUpdate'
                     and pod['containers'][0]['image']==stage['images'][ns],'deployment drift')
    for key,value in placement(old).items():
        stage['require'](pod[key]==value,'unexpected placement')
    policy(app)
    def change(node):
        patch(ns,'deployment',name,{'spec':{'template':{'spec':placement(node)}}})
        print(k(ns,'rollout','status','deployment/'+name,'--timeout=120s'),flush=True)
    try:
        change(new)
        time.sleep(3)
        if app=='portal':
            for _ in range(3):
                portal_health()
        stage['require'](get(ns,'deploy',name)['status'].get('readyReplicas')==1,'not ready')
        print('PASS',app,'on',new,flush=True)
    except BaseException:
        change(old)
        raise


if __name__=='__main__':
    stage['preflight']()
    if sys.argv[1:] == ['--stateless']:
        portal_health()
        rolling('portal')
        rolling('resources')
