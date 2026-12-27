"""Control-node-only OIDC pilot. Run as the project owner after sudo -v."""
import argparse
import base64
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sys
import shlex
import socket
import subprocess
from urllib.parse import urlsplit, parse_qs

import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from keycloak_admin import admin_api
from member_contract import REALM
from nextcloud_identity import CONFIG, fixture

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
    for line in (CONFIG/'nextcloud-user-oidc.env').read_text().splitlines():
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


def advertised(page,pid):
    # Only accept the two local route shapes. Never follow an arbitrary form URL.
    candidates=[html.unescape(page)]
    for v in re.findall(r'<input\b[^>]*\bid="initial-state-[^"]+"[^>]*\bvalue="([^"]+)"',page):
        try:
            candidates.append(base64.b64decode(v,validate=True).decode())
        except ValueError:
            continue
    for item in candidates:
        match=re.search(r'(/(?:index[.]php/)?apps/user_oidc/login/'+str(int(pid))+r')(?=[?"\s&]|$)',
                        item.replace(r'\/','/'))
        if match:
            return match[1]
    return None


def failure_type(r):
    body=html.unescape(r.text).lower()
    if 'could not reach the openid connect provider' in body:
        return 'discovery-unreachable'
    if 'there is no such openid connect provider' in body:
        return 'unknown-provider'
    if 'page not found' in body or '未找到页面' in body:
        return 'page-not-found'
    return 'unclassified'


def begin(s,pid):
    page=request(s,NC+'/login')
    path=advertised(page.text,pid) if page.status_code==200 else None
    print('Login page HTTP',page.status_code,'advertised entry',path or 'not detected',flush=True)
    paths=[path] if path else []
    for prefix in ('','/index.php'):
        route=prefix+'/apps/user_oidc/login/'+str(pid)
        if route not in paths:
            paths.append(route)
    errors=[]
    for path in paths:
        r=request(s,NC+path)
        if r.status_code==404:
            reason=failure_type(r)
            print('HTTP 404',path,reason,flush=True)
            errors.append((reason,r.headers.get('X-Request-ID','')))
            if reason in ('discovery-unreachable','unknown-provider'):
                break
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
    diagnose(pid,errors)
    raise RuntimeError('OIDC redirect unavailable. See checks above.')


# Classify only records for these requests inside ra-app. No log contents leave it.
LOG_CHECK = r"""
$ids=array_slice($argv,1);
$file=getenv('NC_LOG_PATH');
$fp=@fopen($file,'rb');
if (!$fp) {echo "log-unavailable";exit;}
if (fstat($fp)['size']>1048576) fseek($fp,-1048576,SEEK_END);
$codes=[];
while (($line=fgets($fp))!==false) {
    $row=json_decode($line,true);
    if (!in_array($row['reqId']??null,$ids,true)) continue;
    $codes[]='matched';
    if (str_contains($line,'LocalServerException')) $codes[]='local-address-policy';
    if (str_contains($line,'Could not reach the provider')) $codes[]='discovery-failed';
    if (preg_match('/cURL error ([0-9]{1,3})/i',$line,$m)) $codes[]='curl-'.$m[1];
    if (preg_match('/\\b([45][0-9]{2}) (Forbidden|Not Found|Unauthorized|Bad Gateway)/i',$line,$m)) $codes[]='http-'.$m[1];
    if (str_contains($line,'RouteNotFound')) $codes[]='route-missing';
}
echo implode(',',array_unique($codes)) ?: 'no-match';
"""


PROXY_DROP = '/var/www/html/config/zzz-lab-oidc-direct.config.php'
# Keep other hosts, paths, existing proxy settings and certificate checks intact.
DIRECT = r"""<?php
$CONFIG = [];
if (($_SERVER['HTTP_HOST'] ?? '') === 'cloud.lab.apple1ab.site'
    && preg_match('~^/(?:index[.]php/)?apps/user_oidc/(?:login/[0-9]+|code)$~D',
                  explode('?', $_SERVER['REQUEST_URI'] ?? '')[0])) {
    // Guzzle treats .example.org as subdomains only. A literal *. prefix fails.
    $CONFIG['proxyexclude'] = __EXCLUSIONS__;
    // Guzzle consults $_SERVER. libcurl also reads the process environment.
    foreach (['NO_PROXY', 'no_proxy'] as $name) {
        $old = (string)($_SERVER[$name] ?? (getenv($name) ?: ''));
        $list = array_filter(array_map('trim', explode(',', $old)), 'strlen');
        $list[] = 'idp.lab.apple1ab.site';
        $value = implode(',', array_unique($list));
        $_SERVER[$name] = $value;
        if (function_exists('putenv')) {
            putenv($name.'='.$value);
        }
    }
    unset($name, $old, $list, $value);
}
"""


def direct_config(result):
    index=result.get('next_index')
    check(type(index) is int and index>=0,'Unexpected proxy exclusion index')
    # Only a string needs conversion. For arrays, Nextcloud recursively overlays
    # the new numeric slot and leaves sparse and named entries in place.
    if 'csv' in result:
        encoded=base64.b64encode(result['csv'].encode()).decode('ascii')
        existing=f"explode(',',base64_decode('{encoded}',true))"
        value=f"array_merge({existing}, ['.apple1ab.site'])"
    else:
        value=f"[{index} => '.apple1ab.site']"
    return DIRECT.replace('__EXCLUSIONS__',value).encode()


def client_ok(result):
    return result.get('status')==200 and result.get('issuer')==1


def needs_direct(result):
    if client_ok(result):
        return False
    check(result.get('curl')==7 and result.get('local')==1 and
          (result.get('env_proxy') or result.get('nc_proxy')) and
          result.get('direct_issuer')==1 and result.get('gateway')==1,
          'Discovery failed without a confirmed working direct path and proxy. No proxy changes.')
    return True


CLIENT_CHECK = r"""
chdir('/var/www/html');
$_SERVER['SCRIPT_FILENAME']=getcwd().'/occ';
$_SERVER['SCRIPT_NAME']='/occ';
$_SERVER['HTTP_HOST']=$argv[1];
$_SERVER['REQUEST_URI']=$argv[2];
define('OC_CONSOLE',true);
require_once 'lib/base.php';
$config=\OCP\Server::get(\OCP\IConfig::class);
$result=['local'=>(int)$config->getSystemValueBool('allow_local_remote_servers',false)];
try {
    $h=\OCP\Server::get(\OCP\Http\Client\IClientService::class)->newClient();
    $r=$h->get($argv[3].'/.well-known/openid-configuration',['timeout'=>8,'allow_redirects'=>false]);
    $result['status']=$r->getStatusCode();
    $result['issuer']=(int)((json_decode($r->getBody(),true)['issuer']??'')===$argv[3]);
} catch (Throwable $e) {
    $result['policy']=(int)($e instanceof \OCP\Http\Client\LocalServerException);
    $result['status']=(int)$e->getCode();
    if (preg_match('/cURL error ([0-9]{1,3})/i',$e->getMessage(),$m)) $result['curl']=(int)$m[1];
}
$result['nc_proxy']=(int)($config->getSystemValueString('proxy','')!=='');
$result['env_proxy']=0;
foreach (['HTTPS_PROXY','https_proxy','ALL_PROXY','all_proxy'] as $name) {
    if (!empty($_SERVER[$name]) || getenv($name)) $result['env_proxy']=1;
}
$exclude=$config->getSystemValue('proxyexclude',[]);
// Guzzle accepts a comma-separated string as well as arrays with arbitrary keys.
if (is_string($exclude) && $exclude!=='') $result['csv']=$exclude;
$entries=is_array($exclude) ? $exclude : (isset($result['csv']) ? explode(',',$exclude) : []);
$result['next_index']=0;
while (array_key_exists($result['next_index'],$entries)) $result['next_index']++;
$result['exclude_count']=count($entries);
$result['exclude_csv']=(int)isset($result['csv']);
$result['exclude_sparse']=(int)(is_array($exclude) && !array_is_list($exclude));
$result['previous_hash']=hash('sha256',serialize(array_values($entries)));
if (end($entries)==='.apple1ab.site') {
    array_pop($entries);
    $result['before_suffix_hash']=hash('sha256',serialize(array_values($entries)));
}
if (isset($result['curl'])) {
    $c=curl_init($argv[3].'/.well-known/openid-configuration');
    curl_setopt_array($c,[CURLOPT_RETURNTRANSFER=>true,CURLOPT_PROXY=>'',CURLOPT_TIMEOUT=>8,
        CURLOPT_FOLLOWLOCATION=>false,CURLOPT_SSL_VERIFYHOST=>2,CURLOPT_SSL_VERIFYPEER=>true]);
    $body=curl_exec($c);
    $result['direct_curl']=curl_errno($c);
    $result['direct_status']=curl_getinfo($c,CURLINFO_HTTP_CODE);
    $result['gateway']=(int)(curl_getinfo($c,CURLINFO_PRIMARY_IP)==='192.168.1.205');
    $result['direct_issuer']=(int)($result['direct_status']===200 &&
        (json_decode($body?:'{}',true)['issuer']??'')===$argv[3]);
}
echo json_encode($result);
"""


def check_client(pid):
    try:
        raw=docker('php','-r',CLIENT_CHECK,urlsplit(NC).netloc,
                   '/index.php/apps/user_oidc/login/'+str(int(pid)),ISS)
        result=json.loads(raw)
        print('Nextcloud HTTP client (CLI)',{k:result[k] for k in
              ('local','status','issuer','policy','curl','nc_proxy','env_proxy',
               'direct_curl','direct_status','gateway','direct_issuer',
               'exclude_count','exclude_csv','exclude_sparse') if isinstance(result.get(k),int)},flush=True)
        return result
    except Exception:
        print('Nextcloud HTTP client check unavailable')
        return {}


def diagnose(pid,errors):
    check_client(pid)
    try:
        routes=read('router:list','user_oidc')
        print('Registered login route',any(row.get('route')=='user_oidc.login.login' for row in routes),
              'provider id',pid,flush=True)
        ids=[value for _,value in errors if re.fullmatch('[a-zA-Z0-9_-]{8,96}',value)]
        if ids:
            directory=occ('config:system:get','datadirectory')
            log=occ('config:system:get','logfile','--default-value='+directory+'/nextcloud.log')
            result=docker('sh','-ec','export NC_LOG_PATH="$1"; shift; exec php -r "$@"',
                          'probe',log,LOG_CHECK,*ids)
            print('Request diagnostics',result if re.fullmatch('[a-z0-9,-]{1,180}',result) else 'unavailable')
    except Exception:
        print('Request diagnostics unavailable')


def login(account,pid,callback,verify_session=None):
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
        user=info.json()["ocs"]["data"]
        if verify_session is not None:
            verify_session(s,user)
        return user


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
    api=admin_api()
    client,=api('GET',REALM+'/clients?clientId=nextcloud')
    check(not client['enabled'] and not client['redirectUris'] and not client['publicClient']
          and not client['directAccessGrantsEnabled'] and not client['fullScopeAllowed']
          and client['attributes']['pkce.code.challenge.method']=='S256','Unexpected client baseline')
    mapper=fixture('group-mapper')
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
    installed=enabled=direct=False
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
        print('Configured provider',pid,'app',read('app:list')['enabled'].get('user_oidc'),flush=True)
        baseline=check_client(pid)
        if needs_direct(baseline):
            docker('sh','-ec','umask 027; set -C; cat > "$1"','sh',PROXY_DROP,data=direct_config(baseline))
            direct=True
            after=check_client(pid)
            check(client_ok(after),'OIDC proxy exclusion did not restore discovery')
            check(after.get('before_suffix_hash')==baseline['previous_hash'],
                  'Proxy exclusions changed unexpectedly')
            print('Verified direct IdP discovery on OIDC paths only.',flush=True)
        with session() as s:
            s.headers['Accept-Language']='en'
            _,callback,_=begin(s,pid)
        print('Verified callback',callback,'PKCE S256, provider',pid,flush=True)
        enable(api,client,groups[GROUP],account,pid,callback)
    except BaseException:
        try:
            if enabled:
                occ('app:disable','user_oidc')
                check('user_oidc' in read('app:list')['disabled'],'Plugin rollback requires attention')
                print('user_oidc disabled after unsuccessful pilot',flush=True)
        finally:
            try:
                if direct:
                    docker('unlink',PROXY_DROP)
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
