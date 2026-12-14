"""Control-node-only OIDC pilot. Run as the project owner after sudo -v."""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import socket
import subprocess
from urllib.parse import urlsplit, parse_qs

import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
kc = runpy.run_path(str(HERE/'nextcloud-idp-stage.py'))
REALM = kc['REALM']
NC = 'https://cloud.lab.apple1ab.site'
ISS = 'https://idp.lab.apple1ab.site/realms/lab-candidate'
GROUP = '/lab-students'
PILOT_NAME = 'r44qaabf396'
ACCOUNT = ROOT/'target/r44-live.LoLYK9Ot/private/account.json'
DROP = '/var/www/html/config/zz-lab-oidc-pilot.config.php'
CONF = b"""<?php
$CONFIG = ['user_oidc' => [
    'auto_provision' => true, 'soft_auto_provision' => false,
    'enrich_login_id_token_with_userinfo' => true, 'use_pkce' => true,
]];
// The lab issuer resolves to a private IP. Limit this exception to OIDC exchanges.
if (($_SERVER['HTTP_HOST'] ?? '') === 'cloud.lab.apple1ab.site'
    && preg_match('~^/(?:index[.]php/)?apps/user_oidc/(?:login/[0-9]+|code)$~D',
                  explode('?', $_SERVER['REQUEST_URI'] ?? '')[0])) {
    $CONFIG['allow_local_remote_servers'] = true;
}
"""
original_resolver = socket.getaddrinfo


def resolve(host, port, *args, **kwargs):
    if host in ('cloud.lab.apple1ab.site','idp.lab.apple1ab.site') and int(port)==443:
        host='192.168.1.205'
    return original_resolver(host,port,*args,**kwargs)


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def docker(*args, data=None):
    cmd=['sudo','-n','/usr/bin/docker','exec','-i','-u','99','ra-app',*args]
    result=subprocess.run(cmd,input=data,capture_output=True,timeout=75)
    check(result.returncode==0, 'ra-app operation failed: '+str(args[2] if args[0]=='php' else args[0]))
    return result.stdout.decode().strip()


def occ(*args):
    return docker('php','/var/www/html/occ',*args)


def read(*args):
    return json.loads(occ(*args,'--output=json'))


def configure(secret):
    flags=[]
    for line in (kc['CONFIG']/'nextcloud-user-oidc.env').read_text().splitlines():
        if line.startswith('#   --'):
            flags.extend(shlex.split(line[1:]))
    check('--clientsecret-env=NC_OIDC_CLIENT_SECRET' in flags and
          '--group-restrict-login-to-whitelist=1' in flags and
          '--group-forbid-login-without-group=1' in flags, 'Unexpected provider options')
    check(secret and '\n' not in secret,'Invalid client secret')
    docker('sh','-ec','IFS= read -r NC_OIDC_CLIENT_SECRET; export NC_OIDC_CLIENT_SECRET; exec php /var/www/html/occ "$@"',
           'pilot','user_oidc:provider','nextcloud',*flags,data=(secret+'\n').encode())
    return read('user_oidc:provider','nextcloud')


def session():
    s=requests.Session()
    s.trust_env=False
    return s


def request(s,url,body=None):
    response=s.request('POST' if body else 'GET',url,data=body,allow_redirects=False,timeout=25)
    return response


def begin(s,pid):
    for prefix in ('','/index.php'):
        r=request(s,NC+prefix+'/apps/user_oidc/login/'+str(pid))
        if r.status_code==404:
            continue
        url=r.headers.get('Location','')
        check(r.is_redirect and url.partition('?')[0]==ISS+'/protocol/openid-connect/auth',
              f'No Keycloak redirect (HTTP {r.status_code})')
        q=parse_qs(urlsplit(url).query)
        check(q.get('client_id')==['nextcloud'] and q.get('code_challenge_method')==['S256']
              and q.get('code_challenge') and q.get('state'), 'OIDC client, PKCE or state mismatch')
        callback,=q['redirect_uri']
        check(callback in (NC+'/apps/user_oidc/code',NC+'/index.php/apps/user_oidc/code'),
              'Unexpected callback')
        return url,callback,q['state']
    raise RuntimeError('Login routes missing')


def login(account,pid,callback):
    with session() as s:
        url,returned,state=begin(s,pid)
        check(returned==callback,'Callback changed')
        form=request(s,url)
        match=re.search(r'<form[^>]*action="([^"]+)"',form.text)
        check(form.status_code==200 and match,'Keycloak login form missing')
        action=html.unescape(match[1])
        check(action.startswith(ISS+'/login-actions/'),'Unexpected form origin')
        auth=request(s,action,dict(username=account['username'],password=account['password'],credentialId=''))
        target=auth.headers.get('Location','')
        query=parse_qs(urlsplit(target).query)
        check(auth.is_redirect and target.partition('?')[0]==callback and query.get('code')
              and query.get('state')==state,'Unexpected Keycloak response')
        result=request(s,target)
        info=s.get(NC+'/ocs/v2.php/cloud/user?format=json',headers={'OCS-APIRequest':'true'},
                   timeout=20,allow_redirects=False)
        print('callback HTTP',result.status_code,'session HTTP',info.status_code,flush=True)
        if info.status_code != 200:
            check(result.status_code==403 and info.status_code in (401,403), 'Unexpected denial response')
            return None
        check(result.status_code==303,'Unexpected successful login status')
        return info.json()['ocs']['data']


def mount_check(mounts,uid,gid):
    for m in mounts:
        users,groups=m['applicable_users'],m['applicable_groups']
        print('External mount',m['mount_id'],'user rules',len(users),'group rules',len(groups),
              'read-only',bool(m['options'].get('readonly')) if isinstance(m['options'],dict) else 'unknown')
        check((users or groups) and uid not in users and gid not in groups,
              'Pilot held: existing external mount could expose legacy data. No membership granted.')


def mapped(pid,value):
    return hashlib.sha256(f'{pid}_0_{value}'.encode()).hexdigest()


def enable(api,client,group,account,pid,callback):
    path=REALM+'/clients/'+client['id']
    membership=REALM+'/users/'+account['idp_user_id']+'/groups/'+group['id']
    uid=mapped(pid,account['idp_user_id'])
    gid=mapped(pid,GROUP)
    mount_check(read('files_external:list'),uid,gid)
    existing=read('user:list','--limit=1000')
    check(len(existing)<1000, 'Account inventory incomplete')
    for user in existing:
        item=read('user:info',user)
        check(user not in (uid,account['username']) and
              (item.get('email') or '').casefold()!=account['email'].casefold(),
              'Existing account collision, no automatic linking')
    original=dict(enabled=False, redirectUris=[])
    added=False
    try:
        api('PUT',path,json.dumps(dict(enabled=True,redirectUris=[callback])))
        current=api('GET',path)
        check(current['enabled'] and current['redirectUris']==[callback] and not current['publicClient']
              and current['attributes']['pkce.code.challenge.method']=='S256','Client readback mismatch')
        check(login(account,pid,callback) is None and uid not in read('user:list','--limit=1000'),
              'Ungrouped pilot must not get a session or account')
        added=True
        api('PUT',membership)
        for i in range(2):
            data=login(account,pid,callback)
            check(data and data.get('id')==uid and data.get('groups')==[gid],
                  'Pilot identity or group mismatch')
        check(read('user:info',uid)['groups']==[gid],'Unexpected role')
    except BaseException:
        print('Reverting client and pilot membership; retaining any provisioned files.',flush=True)
        try:
            api('PUT',path,json.dumps(original))
        finally:
            if added:
                api('DELETE',membership)
        raise
    print('PASS: ungrouped denied, two student sign-ins, one subject, no admin role.')


def main(apply):
    check(os.geteuid()!=0,'Run as project owner, not root')
    account=json.loads(ACCOUNT.read_text())
    check(account['username']==PILOT_NAME,'Unexpected acceptance account')
    api=kc['admin_api']()
    client,=api('GET',REALM+'/clients?clientId=nextcloud')
    check(not client['enabled'] and not client['redirectUris'] and not client['publicClient']
          and not client['directAccessGrantsEnabled'] and not client['fullScopeAllowed']
          and client['attributes']['pkce.code.challenge.method']=='S256','Unexpected client baseline')
    mapper=kc['fixture']('group-mapper')
    check(any(m.get('protocolMapper')==mapper['protocolMapper'] and m['config']==mapper['config']
              for m in client['protocolMappers']),'Unexpected group mapper')
    user=api('GET',REALM+'/users/'+account['idp_user_id'])
    check(user['enabled'] and user['username']==account['username'] and user['email']==account['email']
          and not api('GET',REALM+'/users/'+user['id']+'/groups'),'Unexpected pilot user')
    groups={g['path']:g for g in api('GET',REALM+'/groups?max=1000')}
    for name in (GROUP,'/lab-teachers'):
        check(not api('GET',REALM+'/groups/'+groups[name]['id']+'/members?max=1'),'Nonempty login group')
    check(not occ('integrity:check-app','user_oidc'),'Plugin integrity failed')
    system=read('config:list','system')['system']
    check(not system.get('debug') and not system.get('user_oidc'),'Unexpected debug or existing OIDC config')
    check('user_oidc' in read('app:list')['disabled'],'Plugin must be staged and disabled')
    mount_check(read('files_external:list'),None,None)
    print('Preflight passed. Keycloak client disabled, pilot ungrouped, plugin verified.',flush=True)
    if not apply:
        return
    socket.getaddrinfo=resolve
    installed=enabled=False
    try:
        docker('sh','-ec','umask 027; set -C; cat > "$1"','sh',DROP,data=CONF)
        installed=True
        occ('app:enable','user_oidc')
        enabled=True
        prior=read('user_oidc:provider')
        if prior:
            check(len(prior)==1 and prior[0]['identifier']=='nextcloud' and
                  prior[0]['discoveryEndpoint']==ISS+'/.well-known/openid-configuration' and
                  prior[0]['clientId']=='nextcloud','Unexpected existing provider')
        secret=api('GET',REALM+'/clients/'+client['id']+'/client-secret')['value']
        provider=configure(secret)
        check(provider['identifier']=='nextcloud' and provider['clientId']=='nextcloud'
              and provider['discoveryEndpoint']==ISS+'/.well-known/openid-configuration','Provider mismatch')
        settings=provider['settings']
        check(settings['mappingUid']=='sub' and settings['mappingGroups']=='groups' and
              settings['groupWhitelistRegex']==r'/^\/(?:lab-students|lab-teachers)$/D' and
              all(settings[k] is True for k in ('uniqueUid','groupProvisioning','restrictLoginToGroups',
                                               'forbidLoginWithoutGroup')), 'Unsafe provider mapping')
        pid=int(provider['id'])
        with session() as s:
            _,callback,_=begin(s,pid)
        print('Verified callback',callback,'PKCE S256, provider',pid,flush=True)
        enable(api,client,groups[GROUP],account,pid,callback)
    except BaseException:
        try:
            if enabled:
                occ('app:disable','user_oidc')
        finally:
            if installed:
                docker('unlink',DROP)
        raise
    finally:
        socket.getaddrinfo=original_resolver


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    try:
        main(parser.parse_args().apply)
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc,RuntimeError) else
                         type(exc).__name__+' (details suppressed)') from None
