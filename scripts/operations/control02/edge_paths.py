"""Add only the second node's HTTPS destination for the two OIDC clients."""
import json
import subprocess
import sys

def main():
    for ns,label in [('lab-cloud','nextcloud'),('lab-coder-official','coder')]:
        rule={'apiVersion':'networking.k8s.io/v1','kind':'NetworkPolicy','metadata':{'name':'oidc-gateway-02','namespace':ns},
              'spec':{'podSelector':{'matchLabels':{'app':label}},'policyTypes':['Egress'],
                      'egress':[{'ports':[{'protocol':'TCP','port':443}],'to':[{'ipBlock':{'cidr':'192.168.1.206/32'}}]}]}}
        k=['kubectl','-n',ns]
        raw=subprocess.check_output(k+['get','netpol','oidc-gateway-02','-o','json','--ignore-not-found'])
        if raw:
            if json.loads(raw)['spec']!=rule['spec']:
                raise RuntimeError('policy drift')
            if sys.argv[1:]==['--rollback']:
                subprocess.run(k+['delete','netpol','oidc-gateway-02'],check=True)
        elif sys.argv[1:]==['--apply']:
            subprocess.run(k+['create','-f','-'],input=json.dumps(rule).encode(),check=True)
    if sys.argv[1:]==['--rollback']:
        return
    for ns,obj,container in [('lab-coder-official','deploy/coder','coder'),('lab-cloud','cloud-0','app')]:
        for addr in ['192.168.1.205','192.168.1.206']:
            p=subprocess.run(['kubectl','-n',ns,'exec',obj,'-c',container,'--','curl','-sS','--noproxy','*',
                '--max-time','3','--resolve','idp.lab.apple1ab.site:443:'+addr,'-o','/dev/null','-w','%{http_code}',
                'https://idp.lab.apple1ab.site/realms/lab-candidate/.well-known/openid-configuration'],capture_output=True)
            print(ns,addr,p.returncode,p.stdout.decode()[:3],flush=True)
            if addr == "192.168.1.206" and (p.returncode or p.stdout.strip() != b"200"):
                raise SystemExit(f"{ns} cannot reach IdP via 02")


if __name__=='__main__':
    main()
