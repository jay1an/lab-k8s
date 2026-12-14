"""Stage the cloud-only certificate and a control-node-only Nextcloud HTTPS route."""
import argparse
import fcntl
import grp
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
link = runpy.run_path(str(ROOT/'scripts/operations/nextcloud-idp-link.py'))
gateway = runpy.run_path(str(ROOT/'deploy/platform/nextcloud/cloud-gateway-plan.py'))
run, check = link['run'], link['check']
CLOUD = gateway['CLOUD']
IP = link['ADDRESS']
URL = 'https://'+CLOUD
BUNDLE = Path('/root/.acme.sh')/(CLOUD+'_ecc')
STORE = Path('/opt/lab-portal/nextcloud-tls')
CERT, KEY = STORE/'chain.pem', STORE/'key.pem'
DROP = '/var/www/html/config/lab-cloud.config.php'
APP = '/var/www/html/custom_apps/user_oidc'
HASH = '6f13fa0477144a6812d8648626c64cee91807d1d0b60ca41424543086b9e2775'


def php_config(index):
    # ra-web sets X-Forwarded-Proto from its HTTP hop. Only the new host uses TLS.
    return """<?php
$CONFIG = ['trusted_domains' => [%d => 'cloud.lab.apple1ab.site']];
if (($_SERVER['HTTP_HOST'] ?? '') === 'cloud.lab.apple1ab.site') {
    $CONFIG['overwriteprotocol'] = 'https';
}
""" % index


def nc(*args):
    return run('docker','exec','-u','99','ra-app',*args)


def occ(*args):
    return nc('php','/var/www/html/occ',*args)


def incoming(args, data):
    p = subprocess.run(['docker','exec','-i','-u','99','ra-app',*args],
                       input=data, capture_output=True, timeout=90)
    check(p.returncode == 0, 'Container staging failed: '+args[0])


def config(original):
    cfg = gateway['plan'](original,CERT,KEY)['rendered']
    server, = [s for s in cfg['apps']['http']['servers'].values() if s.get('listen')==[IP+':443']]
    route = server['routes'][0]
    check(route['match']==[{'host':[CLOUD]}], 'Unexpected gateway route')
    route['match'][0]['remote_ip']={'ranges':[IP+'/32']}
    server['routes'].insert(1, {'match':[{'host':[CLOUD]}],
        'handle':[{'handler':'static_response','status_code':403}], 'terminal':True})
    return cfg


def tls():
    gateway['cert_info'](BUNDLE/'fullchain.cer', BUNDLE/(CLOUD+'.key'))
    gid=grp.getgrnam('lab-portal-gateway').gr_gid
    STORE.mkdir(mode=0o750, exist_ok=True)
    check(not STORE.is_symlink() and STORE.stat().st_uid==0 and
          STORE.stat().st_mode & 0o022 == 0, 'Unexpected certificate directory')
    os.chown(STORE,0,gid)
    STORE.chmod(0o750)
    for p in (CERT,KEY):
        check(not p.is_symlink() and (not p.exists() or p.is_file() and p.stat().st_uid==0),
              'Unexpected certificate destination')
        p.touch(mode=0o640)
        os.chown(p,0,gid)
        p.chmod(0o640)
    # acme invokes this on initial install too. Only restart after the route is active.
    hook = (f'chown root:lab-portal-gateway {KEY} {CERT} && chmod 640 {KEY} {CERT} && '
            f'if grep -Fq "{CERT}" /etc/lab-portal/caddy.json; then '
            '/etc/lab-portal/caddy validate --config /etc/lab-portal/caddy.json && '
            'systemctl restart lab-portal-gateway.service; fi')
    run('/root/.acme.sh/acme.sh','--home','/root/.acme.sh','--install-cert','--ecc',
        '-d',CLOUD,'--key-file',str(KEY),'--fullchain-file',str(CERT),'--reloadcmd',hook)
    gateway['cert_info'](CERT,KEY)
    for p in (CERT,KEY):
        check(p.stat().st_mode & 0o777 == 0o640, 'Certificate file permission mismatch')
        run('runuser','-u','lab-portal-gateway','--','test','-r',str(p))
    print('Cloud-only certificate and renewal hook installed',flush=True)


def request(path):
    reply=run('curl','--noproxy','*','--resolve',CLOUD+':443:'+IP,'-sS','--max-time','10',
              '-o','/dev/null','-w','%{http_code}|%{redirect_url}',URL+path)
    code, redirect=reply.split('|',1)
    return int(code),urlsplit(redirect)


def verify():
    link['healthy']()
    check(link['probe']('normal')[3], 'IdP discovery failed')
    status=json.loads(run('curl','--noproxy','*','--resolve',CLOUD+':443:'+IP,
                          '-fsS','--max-time','10',URL+'/status.php'))
    check(status['installed'] and not status['maintenance'], 'Cloud status failed')
    code,loc=request('/')
    print('cloud root',code,loc.scheme,loc.hostname,flush=True)
    check(code in (301,302,303,307,308) and loc.scheme=='https' and loc.netloc==CLOUD,
          'Unexpected cloud redirect')
    for path in ('/login','/index.php/login'):
        code,_=request(path)
        if code==200:
            print('cloud login',path,code,flush=True)
            break
    else:
        raise RuntimeError('Cloud login failed')
    run('curl','--noproxy','*','-fsS','--max-time','8','-o','/dev/null','http://'+IP+':8080/status.php')


def plugin():
    apps=json.loads(occ('app:list','--output=json'))
    check('user_oidc' not in apps['enabled'],'Unexpected active provider')
    if 'user_oidc' not in apps['disabled']:
        archive=(ROOT/'target/review-r45.Q8MXYK2w/cache/user_oidc.tar.gz').read_bytes()
        check(hashlib.sha256(archive).hexdigest()==HASH,'Plugin archive mismatch')
        incoming(['sh','-ec','''cd /var/www/html/custom_apps
test ! -e user_oidc
d=$(mktemp -d .lab-oidc.XXXXXXXX)
tar -xzf - -C "$d"
test -f "$d/user_oidc/appinfo/signature.json"
mv -T "$d/user_oidc" user_oidc
rmdir "$d"'''],archive)
    check(occ('app:getpath','user_oidc')==APP, 'Unexpected user_oidc path')
    check(not occ('integrity:check-app','user_oidc'), 'Check plugin integrity')
    check('user_oidc' in json.loads(occ('app:list','--output=json'))['disabled'],'Expected disabled plugin')
    print('user_oidc staged, integrity checked, still disabled',flush=True)


def main(apply):
    current=link['CURRENT']
    base=current.resolve(strict=True)
    check(current.is_symlink() and base.parent==link['RELEASES'] and base.stat().st_uid==0,'Unexpected release')
    old=json.loads((base/'caddy.json').read_text())
    if CLOUD in gateway['all_hosts'](old['apps']['http']):
        verify()
        if apply:
            plugin()
        return
    link['healthy']()
    check(link['probe']('normal')[3],'IdP unavailable')
    gateway['cert_info'](BUNDLE/'fullchain.cer',BUNDLE/(CLOUD+'.key'))
    hosts=json.loads(occ('config:system:get','trusted_domains','--output=json'))
    check(isinstance(hosts,list) and CLOUD not in hosts, 'Check trusted domains')
    nc('test','-w','/var/www/html/config')
    nc('test','!','-e',DROP)
    print('Verified certificate, IdP, portal and trusted domain baseline',flush=True)
    if not apply:
        return
    tls()
    dest=link['stage'](base,config(old))
    print('Previous gateway',base,'candidate',dest,flush=True)
    added = switched = False
    try:
        incoming(['sh','-ec','umask 027; set -C; cat > "$1"','sh',DROP],php_config(len(hosts)).encode())
        added=True
        nc('php','-l',DROP)
        check(json.loads(occ('config:system:get','trusted_domains','--output=json'))==hosts+[CLOUD],
              'Unexpected domain changes')
        switched=True
        link['switch'](dest)
        verify()
    except BaseException:
        print('Reverting cloud route and dedicated config. Certificate retained.',flush=True)
        try:
            if switched:
                link['switch'](base)
        finally:
            if added:
                nc('unlink',DROP)
        link['healthy']()
        raise
    print('HTTPS verified on control node only. Existing logins unchanged.',flush=True)
    plugin()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    check(os.geteuid()==0,'Run via sudo from the host terminal')
    os.chdir('/')
    os.umask(0o077)
    with open('/run/lock/lab-candidate-a1.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            main(args.apply)
        except Exception as exc:
            raise SystemExit(str(exc) if isinstance(exc,(RuntimeError,ValueError)) and not isinstance(exc,json.JSONDecodeError)
                             else type(exc).__name__+' (details suppressed)') from None
