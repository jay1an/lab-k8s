"""Check or apply a narrow ra-app route to the existing lab Keycloak gateway."""
import argparse
import copy
import fcntl
import grp
import ipaddress
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import fnmatch
import re

HOST = 'idp.lab.apple1ab.site'
ADDRESS = '192.168.1.205'
REALM = '/realms/lab-candidate'
DISCOVERY = REALM + '/.well-known/openid-configuration'
PREFIX = REALM + '/protocol/openid-connect/'
PATHS = {'GET': [DISCOVERY, PREFIX+'certs', PREFIX+'userinfo'],
         'POST': [PREFIX+'token', PREFIX+'userinfo']}
CURRENT = Path('/etc/lab-portal')
RELEASES = Path('/opt/lab-portal/releases')
UNIT = 'lab-portal-gateway.service'
COMPOSE = Path('/opt/research-archive/docker-compose.yml')
ENTRY = f'{ADDRESS} {HOST} # lab-nextcloud-r45'


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(*args):
    p = subprocess.run(args, capture_output=True, text=True, timeout=45)
    check(p.returncode == 0, f'{args[0]} {args[1]} failed ({p.returncode})')
    return p.stdout.strip()


def render(original, source):
    ip = ipaddress.IPv4Address(source)
    check(ip.is_private and not ip.is_loopback, 'unexpected address')
    cfg = copy.deepcopy(original)
    servers = [s for s in cfg['apps']['http']['servers'].values()
               if s.get('listen') == [ADDRESS + ':443']]
    check(len(servers) == 1, 'expected one private listener')
    routes = servers[0]['routes']
    check(routes[-1].get('handle') == [{'handler':'static_response','status_code':403}]
          and not routes[-1].get('match'), 'unexpected gateway fallback')
    found = {}
    for i, route in enumerate(routes):
        for m in route.get('match', []):
            if HOST not in m.get('host', []):
                continue
            ranges = m.get('remote_ip', {}).get('ranges', [])
            print('IdP route', i, m.get('method', ['*']), 'ranges', ranges,
                  'handler', route['handle'][0]['handler'])
            if 'GET' not in m.get('method', ['GET']) or not any(
                    fnmatch.fnmatchcase(DISCOVERY, path) for path in m.get('path', ['*'])):
                continue
            if not ranges or any(ip in ipaddress.ip_network(r, strict=False) for r in ranges):
                raise RuntimeError('Existing route may match discovery, refusing to override it')
    for method, paths in PATHS.items():
        for i, route in enumerate(routes):
            if len(route.get('match', [])) != 1:
                continue
            m = route['match'][0]
            if (set(m) == {'host','method','path','remote_ip'} and m['host'] == [HOST]
                    and m['method'] == [method] and sorted(m['path']) == sorted(paths)
                    and len(route['handle']) == 1 and route['handle'][0]['handler'] == 'reverse_proxy'
                    and route.get('terminal') is True):
                found[method] = (i, route)
                break
    check(len(found) == 2, 'Expected two existing scoped OIDC routes')
    additions = []
    for i, route in found.values():
        new = copy.deepcopy(route)
        new['match'][0]['remote_ip'] = {'ranges':[str(ip)+'/32']}
        additions.append(new)
    pos = min(i for i, _ in found.values())
    routes[pos:pos] = additions
    return cfg


def switch(path):
    with tempfile.TemporaryDirectory(dir=CURRENT.parent) as tmp:
        link = Path(tmp)/'next'
        link.symlink_to(path)
        link.replace(CURRENT)
    run('systemctl', 'restart', UNIT)


def stage(base, cfg):
    dest = Path(tempfile.mkdtemp(prefix='nextcloud-idp-', dir=RELEASES))
    gid = grp.getgrnam('lab-portal-gateway').gr_gid
    os.chown(dest, 0, gid)
    dest.chmod(0o750)
    for item in base.iterdir():
        if item.name != 'caddy.json':
            (dest/item.name).symlink_to(item)
    path = dest/'caddy.json'
    path.write_text(json.dumps(cfg, indent=2)+'\n')
    os.chown(path, 0, gid)
    path.chmod(0o640)
    run('runuser','-u','lab-portal-gateway','--',str(dest/'caddy'),'validate','--config',str(path))
    return dest


PHP = r'''
$host="idp.lab.apple1ab.site";
$issuer="https://$host/realms/lab-candidate";
$c=curl_init($issuer."/.well-known/openid-configuration");
curl_setopt_array($c,[CURLOPT_RETURNTRANSFER=>true,CURLOPT_PROXY=>"",CURLOPT_TIMEOUT=>8,
 CURLOPT_SSL_VERIFYPEER=>true,CURLOPT_SSL_VERIFYHOST=>2]);
if ($argv[1]==="pinned") curl_setopt($c,CURLOPT_RESOLVE,["$host:443:192.168.1.205"]);
$data=curl_exec($c);
echo json_encode([curl_errno($c),curl_getinfo($c,CURLINFO_HTTP_CODE),
 curl_getinfo($c,CURLINFO_LOCAL_IP), (json_decode($data?:'{}',true)['issuer']??'')===$issuer]);
'''


def probe(mode):
    result = json.loads(run('docker','exec','-u','99','ra-app','php','-r',PHP,mode))
    print(mode, 'curl, HTTP, source, issuer:', result, flush=True)
    return result


def healthy():
    for host, path in [('coder.lab.apple1ab.site','/lab/'), (HOST, DISCOVERY)]:
        code = run('curl','--noproxy','*','-sS','--max-time','6','--resolve',
                   host+':443:'+ADDRESS,'-o','/dev/null','-w','%{http_code}','https://'+host+path)
        check(code == '200', host+' health '+code)


def compose_change(text):
    import yaml
    doc = yaml.safe_load(text)
    expected = copy.deepcopy(doc)
    app = copy.deepcopy(doc['services']['app'])
    expected['services']['app'] = app
    check('extra_hosts' not in app, 'Existing extra_hosts needs review')
    lines = text.splitlines(keepends=True)
    indices = [i for i,line in enumerate(lines) if re.fullmatch(r' +app:\s*(?:#.*)?',line)]
    check(len(indices)==1, 'Ambiguous compose service')
    i = indices[0]
    indent = next(re.match(' +',line).group() for line in lines[i+1:] if line.strip() and not line.lstrip().startswith('#'))
    entry = HOST+'='+ADDRESS
    lines.insert(i+1, indent+'extra_hosts: ["'+entry+'"]\n')
    app['extra_hosts'] = [entry]
    new = ''.join(lines)
    check(yaml.safe_load(new)==expected, 'Unexpected compose change')
    return new


def main(apply):
    base = CURRENT.resolve(strict=True)
    check(CURRENT.is_symlink() and base.parent == RELEASES and base.stat().st_uid==0, 'Unexpected gateway')
    healthy()
    identity = run('docker','inspect','-f',
                   '{{index .Config.Labels "com.docker.compose.service"}} {{index .Config.Labels "com.docker.compose.project.config_files"}}','ra-app')
    check(identity == 'app '+str(COMPOSE), 'ra-app compose service or project file changed')
    err,status,source,valid = probe('pinned')
    normal = probe('normal')
    if normal[1]==200 and normal[3]:
        print('Already connected')
        return
    check(normal[0]==6, 'Expected DNS failure')
    check((err,status,valid)==(0,403,False), 'Unexpected pinned result')
    nets = json.loads(run('docker','inspect','-f','{{json .NetworkSettings.Networks}}','ra-app'))
    check(source in [n['IPAddress'] for n in nets.values()], 'Unexpected ra-app egress')
    cfg = render(json.loads((base/'caddy.json').read_text()), source)
    check(COMPOSE.is_file() and not COMPOSE.is_symlink() and COMPOSE.stat().st_uid==0,'Unexpected compose path')
    old = COMPOSE.read_text()
    check(not (COMPOSE.stat().st_mode & 0o022), 'Unexpected compose write permissions')
    new = compose_change(old)
    hosts = run('docker','exec','ra-app','cat','/etc/hosts')
    check(all(HOST not in line.split('#')[0].split() for line in hosts.splitlines()),'Existing IdP host mapping')
    print('Plan: two scoped OIDC routes for',source+'/32','and ra-app extra_hosts')
    if not apply:
        return
    with tempfile.TemporaryDirectory(dir=COMPOSE.parent) as tmp:
        candidate = Path(tmp)/'compose.yml'
        candidate.write_text(new)
        shutil.copystat(COMPOSE,candidate)
        os.chown(candidate,0,COMPOSE.stat().st_gid)
        def resolved(path):
            return json.loads(run('docker','compose','--project-directory',str(COMPOSE.parent),
                                  '-f',str(path),'config','--format','json'))
        before = resolved(COMPOSE)
        after = resolved(candidate)
        extra = after['services']['app'].pop('extra_hosts')
        check(extra in ([HOST+'='+ADDRESS], [HOST+':'+ADDRESS], {HOST:ADDRESS})
              and before == after, 'Unexpected resolved Compose difference')
        dest = stage(base,cfg)
        backup = COMPOSE.with_name('docker-compose.yml.before-'+dest.name)
        check(not backup.exists(),'Backup already exists')
        shutil.copy2(COMPOSE,backup)
        os.chown(backup,0,COMPOSE.stat().st_gid)
        print('Rollback release',base,'compose backup',backup,flush=True)
        changed = False
        try:
            print("Switching gateway", flush=True)
            switch(dest)
            healthy()
            check(probe('pinned')==[0,200,source,True],'Gateway did not resolve 403')
            check(COMPOSE.read_text()==old,'Compose changed')
            candidate.replace(COMPOSE)
            changed = True
            run('docker','exec','-u','0','ra-app','sh','-c','printf "%s\\n" "$1" >> /etc/hosts','sh',ENTRY)
            check(probe('normal')==[0,200,source,True],'Normal resolution failed')
            healthy()
        except BaseException:
            print('Rolling back gateway and local changes',flush=True)
            try:
                if changed:
                    backup.replace(COMPOSE)
                    run('docker','exec','-u','0','ra-app','sh','-c',
                        'v=$(grep -Fvx "$1" /etc/hosts) && printf "%s\\n" "$v" > /etc/hosts','sh',ENTRY)
            finally:
                switch(base)
                healthy()
            raise
    print('PASS: ra-app discovery, Coder and IdP. Recheck /32 after container address changes.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args=parser.parse_args()
    check(os.geteuid()==0, 'Run from the control node terminal using sudo')
    os.umask(0o077)
    os.chdir('/')
    with open('/run/lock/lab-candidate-a1.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:
            main(args.apply)
        except Exception as exc:
            sys.exit(str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__+' (details suppressed)')
