"""Enable one lab browser for the existing student pilot. Never delete accounts or files."""
import argparse
import copy
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import runpy
import sys
from urllib.parse import parse_qs

here = Path(__file__).resolve().parent
cloud = runpy.run_path(str(here/'nextcloud-https.py'))
link = cloud['link']
check, occ = link['check'], cloud['occ']
HOST, IP = cloud['CLOUD'], cloud['IP']
ENTRY = '/apps/user_oidc/login/1'


def device_range(value):
    addr = ipaddress.IPv4Address(value)
    check(any(addr in ipaddress.ip_network(n) for n in ('192.168.1.0/24','100.64.0.0/10'))
          and str(addr) not in (IP,'192.168.1.0','192.168.1.1','192.168.1.255',
                                '100.64.0.0','100.64.0.1','100.127.255.255'),
          'Use the individual lab LAN or Tailscale IPv4 of the browser device')
    return str(addr)+'/32'


def render(original, device):
    config=copy.deepcopy(original)
    server,=[s for s in config['apps']['http']['servers'].values() if s.get('listen')==[IP+':443']]
    route,deny=server['routes'][:2]
    check(route=={**cloud['gateway']['cloud_route'](),
                  'match':[{'host':[HOST],'remote_ip':{'ranges':[IP+'/32']}}]}
          and deny=={'match':[{'host':[HOST]}],'terminal':True,
                     'handle':[{'handler':'static_response','status_code':403}]},
          'Cloud routes changed; no switch')
    route['match'][0]['remote_ip']['ranges'].append(device_range(device))
    # Redirect only the new HTTPS hostname. Local emergency login stays on .205.
    server['routes'].insert(0,{'match':[{'host':[HOST],'method':['GET','HEAD'],
        'path':['/login','/index.php/login'],'remote_ip':{'ranges':[device_range(device)]}}],
        'handle':[{'handler':'static_response','status_code':302,'headers':{
            'Location':[ENTRY], 'Cache-Control':['no-store']}}],'terminal':True})
    return config


def read(*args):
    return json.loads(occ(*args,'--output=json'))


def inventory():
    import hashlib
    provider,=read('user_oidc:provider')
    check(provider['identifier']=='nextcloud' and provider['id']==1 and provider['clientId']=='nextcloud',
          'Provider changed')
    gid=hashlib.sha256(b'1_0_/lab-students').hexdigest()
    names=read('user:list','--limit=1000')
    check(len(names)==6 and all(n and not n.startswith('-') for n in names),'Account inventory changed')
    users={n:read('user:info',n) for n in names}
    local=[n for n,u in users.items() if u['backend']=='Database']
    admins=[n for n,u in users.items() if 'admin' in u['groups']]
    oidc=[n for n,u in users.items() if u['backend']=='user_oidc']
    check(len(local)==5 and len(admins)==1 and admins[0] in local and len(oidc)==1
          and users[oidc[0]]['groups']==[gid] and all(u['enabled'] for u in users.values()),
          'Expected four local members, one local administrator and one student')
    mount,=read('files_external:list')
    groups=set(mount['applicable_groups'])
    check(not mount['applicable_users'] and len(groups)==2 and gid not in groups
          and all(groups.intersection(users[n]['groups']) for n in local),'External mount changed')
    folders=read('groupfolders:list')
    rows=folders.values() if isinstance(folders,dict) else folders
    check(len(folders)==2 and all(isinstance(f.get('groups'),dict) and gid not in f['groups']
                                  for f in rows),'Shared folders changed')
    return [n for n in local if n not in admins], admins[0], oidc[0]


def verify():
    link['healthy']()
    check(link['probe']('normal')[3],'Issuer probe failed')
    request=cloud['request']
    code,loc=request(ENTRY)
    params=parse_qs(loc.query)
    check(code in (302,303) and loc.scheme=='https' and loc.netloc==link['HOST']
          and loc.path==link['PREFIX']+'auth' and params.get('code_challenge_method')==['S256']
          and params.get('client_id')==['nextcloud']
          and params.get('redirect_uri')==[cloud['URL']+'/apps/user_oidc/code'],'Unexpected OIDC redirect')
    check(request('/login?direct=1')[0]==200,'Emergency login form missing')


def apply(base,dest,members,admin,student):
    disabled=[]
    switched=False
    try:
        for name in members:
            disabled.append(name)
            occ('user:disable',name)
            check(read('user:info',name)['enabled'] is False,'Member still enabled')
        check(all(read('user:info',n)['enabled'] for n in (admin,student)),'Protected user disabled')
        verify()
        switched=True
        link['switch'](dest)
        verify()
    except BaseException:
        steps=[]
        if switched:
            steps.append(lambda:link['switch'](base))
        steps.extend(lambda n=n:occ('user:enable',n) for n in disabled)
        failed=0
        for step in steps:
            try:
                step()
            except Exception:
                failed+=1
        print('Rollback operations failed:',failed,flush=True)
        raise


def main(args):
    current=link['CURRENT']
    base=current.resolve(strict=True)
    check(current.is_symlink() and base.parent==link['RELEASES'] and base.stat().st_uid==0,'Unexpected gateway')
    cfg=render(json.loads((base/'caddy.json').read_text()),args.device)
    members,admin,student=inventory()
    cloud['verify']()
    print('Verified pilot baseline. Plan: disable four local members, keep local admin, default OIDC, add',device_range(args.device),flush=True)
    if args.apply:
        dest=link['stage'](base,cfg)
        print('Previous gateway',base,flush=True)
        apply(base,dest,members,admin,student)
        print('PASS: four local members disabled, administrator and student retained, OIDC redirect and emergency form checked. Test from device.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device',required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    check(os.geteuid()==0,'Run from the host terminal with sudo')
    os.chdir('/')
    os.umask(0o077)
    with open('/run/lock/lab-candidate-a1.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            main(args)
        except Exception as exc:
            sys.exit(str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__+' (details suppressed)')
