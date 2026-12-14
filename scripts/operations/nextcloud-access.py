"""Match the Coder LAN and Tailscale ranges for the existing student pilot. Never delete accounts or files."""
import argparse
import copy
import fcntl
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


CODER = 'coder.lab.apple1ab.site'
TAIL = '100.64.0.1'


def portal_ranges(server):
    # Only the web portal route, never the broader set of all gateway sources.
    matches = [m for r in server['routes'] for m in r.get('match', [])
               if CODER in m.get('host', []) and '/lab/*' in m.get('path', [])
               and len(r.get('handle', [])) == 1 and r['handle'][0]['handler'] == 'reverse_proxy']
    check(len(matches) == 1, 'Expected one Coder /lab/* reverse proxy match')
    match = matches[0]
    check(set(match) == {'host', 'path', 'remote_ip'} and set(match['remote_ip']) == {'ranges'},
          'Review additional Coder portal conditions before rollout')
    ranges = match['remote_ip']['ranges']
    expected = {'192.168.1.0/24', '100.64.0.0/10'}
    check(set(ranges) in (expected, expected | {IP+'/32'}), 'Unexpected Coder LAN/Tailscale ranges')
    return list(ranges)


def render(original):
    config = copy.deepcopy(original)
    server, = [s for s in config['apps']['http']['servers'].values() if s.get('listen') == [IP+':443']]
    route, deny = server['routes'][:2]
    check(route == {**cloud['gateway']['cloud_route'](),
                   'match':[{'host':[HOST],'remote_ip':{'ranges':[IP+'/32']}}]}
          and deny == {'match':[{'host':[HOST]}],'terminal':True,
                       'handle':[{'handler':'static_response','status_code':403}]},
          'Cloud routes changed; no switch')
    ranges = portal_ranges(server)
    route['match'][0]['remote_ip']['ranges'] = ranges
    # Keep the emergency login form on the controller. The regular entry uses Keycloak.
    local = {'remote_ip':{'ranges':[IP+'/32']}}
    login = {'host':[HOST], 'path':['/login','/index.php/login']}
    server['routes'][:0] = [
        {'match':[{**login,'method':['GET','HEAD'],'remote_ip':{'ranges':ranges},
                   'not':[{**local,'query':{'direct':['1']}}]}],
         'handle':[{'handler':'static_response','status_code':302,
                    'headers':{'Location':[ENTRY],'Cache-Control':['no-store']}}],'terminal':True},
        {'match':[{**login,'method':['POST'],'not':[local]}],
         'handle':[{'handler':'static_response','status_code':403}],'terminal':True},
    ]
    return config


def verify_access():
    for source in (IP, TAIL):
        for host, path, expected in ((CODER,'/lab/',200), (link['HOST'],link['DISCOVERY'],200),
                                     (HOST,'/status.php',200), (HOST,'/login',302)):
            reply = link['run']('curl','--noproxy','*','--max-time','8','-sS',
                '--interface','host!'+source,'--resolve',host+':443:'+IP,'-o','/dev/null',
                '-w','%{http_code}|%{redirect_url}','https://'+host+path)
            code, target = reply.split('|',1)
            check(code==str(expected) and (expected!=302 or target==cloud['URL']+ENTRY),
                  f'{source} {host}{path} returned unexpected status or redirect: {code}')
        print('PASS local source',source,'portal, IdP, cloud and login redirect',flush=True)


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
        verify_access()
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
    cfg=render(json.loads((base/'caddy.json').read_text()))
    members,admin,student=inventory()
    cloud['verify']()
    server, = [s for s in cfg['apps']['http']['servers'].values() if s.get('listen') == [IP+':443']]
    print('Verified pilot. Disable four legacy members, retain admin, match Coder:',portal_ranges(server),flush=True)
    if args.apply:
        dest=link['stage'](base,cfg)
        print('Previous gateway',base,flush=True)
        apply(base,dest,members,admin,student)
        print('PASS: four local members disabled, administrator and student retained, OIDC redirect and emergency form checked. Test from the LAN and Tailscale.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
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
