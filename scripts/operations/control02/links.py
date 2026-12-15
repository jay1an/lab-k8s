"""Check DNS, Keycloak discovery and Coder via the production gateway from a 02 pod."""
import json, subprocess, secrets, runpy
from pathlib import Path
b=runpy.run_path(str(Path(__file__).resolve().parents[1]/'platform-backup/backup.py'))
k=['kubectl','-n','lab-coder-official']
name='check-path-'+secrets.token_hex(4)
pod={'apiVersion':'v1','kind':'Pod','metadata':{'name':name},'spec':{
    'nodeSelector':{'kubernetes.io/hostname':'lab-control-02'},'restartPolicy':'Never',
    'tolerations':[{'key':x,'operator':'Exists','effect':'NoSchedule'} for x in ('node.kubernetes.io/unschedulable','lab.example/reserved')],
    'automountServiceAccountToken':False,'activeDeadlineSeconds':100,'terminationGracePeriodSeconds':1,
    'securityContext':{'runAsUser':999,'runAsNonRoot':True,'seccompProfile':{'type':'RuntimeDefault'}},
    'containers':[{'name':'test','image':b['IMAGE'],'imagePullPolicy':'Never','command':['sleep','90'],
    'securityContext':{'readOnlyRootFilesystem':True,'allowPrivilegeEscalation':False,'capabilities':{'drop':['ALL']}}}]}}
subprocess.run(k+['create','-f','-'],input=json.dumps(pod).encode(),check=True)
try:
    subprocess.run(k+['wait','--for=condition=Ready','pod/'+name,'--timeout=45s'],check=True)
    subprocess.run(k+['exec','-i',name,'--','sh','-c','cat >/dev/shm/roots.pem'],input=Path('/etc/ssl/certs/ca-certificates.crt').read_bytes(),check=True)
    for host,path in [('idp.lab.apple1ab.site','/realms/lab-candidate/.well-known/openid-configuration'),('coder.lab.apple1ab.site','/healthz')]:
        cmd=k+['exec',name,'--','sh','-c',"""getent ahostsv4 "$1" |head -1
printf 'GET %s HTTP/1.1\\r\\nHost: %s\\r\\nConnection: close\\r\\n\\r\\n' "$2" "$1" | timeout 8 openssl s_client -quiet -CAfile /dev/shm/roots.pem -connect 192.168.1.205:443 -servername "$1" -verify_hostname "$1" -verify_return_error |head -1""",'check',host,path]
        lines=subprocess.check_output(cmd,text=True).splitlines()
        if (len(lines)!=2 or lines[0].split()[:1]!=['192.168.1.205'] or
                lines[1].split()[:2]!=['HTTP/1.1','200']):
            raise SystemExit('Unexpected DNS or gateway response for '+host)
        print(host,'DNS and HTTPS 200')
finally:
    subprocess.run(k+['delete','pod',name,'--timeout=45s'],check=True)
