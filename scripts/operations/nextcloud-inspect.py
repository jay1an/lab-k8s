"""Read-only inventory for the host terminal. Do not print credentials or user names."""
import json
import subprocess
import re
import sys


def docker(*args):
    return subprocess.check_output(['sudo', '/usr/bin/docker', *args],
                                   text=True, timeout=60).strip()


def select(rows):
    return [row['ID'] for row in rows if any(
        part.strip().split('->')[0].endswith(':8080') and '->' in part
        for part in row['Ports'].split(','))]


def upstream_hosts(conf):
    # Keep only literal upstream names. Never echo nginx config, headers or URLs.
    conf = re.sub(r'#[^\n]*', '', conf)
    names = set(re.findall(
        r'\b(?:proxy_pass|fastcgi_pass)\s+(?:https?://)?([\w.-]+)(?=[:/;\s])', conf))
    for name, body in re.findall(r'\bupstream\s+([\w.-]+)\s*\{([^{}]*)\}', conf):
        if name in names:
            names.remove(name)
            names.update(re.findall(r'\bserver\s+([\w.-]+)(?=[:;\s])', body))
    return names


def networks(cid):
    return json.loads(docker('inspect', '--format', '{{json .NetworkSettings.Networks}}', cid)) or {}


def resolve(rows, front):
    row = next(r for r in rows if r['ID'] == front)
    print('frontend', row['Names'], row['Image'], flush=True)
    if 'nextcloud' in row['Image'].lower():
        return front
    if 'nginx' not in row['Image'].lower():
        raise SystemExit('Unknown frontend. No occ commands executed.')
    hosts = upstream_hosts(docker('exec', front, 'nginx', '-T'))
    print('literal upstreams', sorted(hosts))
    shared = networks(front)
    targets = []
    for r in rows:
        if r['ID'] == front:
            continue
        nets = networks(r['ID'])
        common = nets.keys() & shared.keys()
        if not common:
            continue
        names = {r['Names']}
        for k in common:
            names.update(nets[k].get('Aliases') or [])
            names.add(nets[k].get('IPAddress'))
        print('peer', r['Names'], r['Image'], 'matched', sorted(names & hosts), flush=True)
        if names & hosts:
            targets.append(r['ID'])
    if not targets:
        # Dynamic proxy_pass: probe only an unambiguous Nextcloud image on this network.
        targets = [r['ID'] for r in rows if not hosts and 'nextcloud' in r['Image'].lower()
                   and networks(r['ID']).keys() & shared.keys()]
    apps = []
    for cid in targets:
        try:
            docker('exec', cid, 'sh', '-c',
                   'test -f /var/www/html/occ && test -f /var/www/html/version.php && '
                   'test -f /var/www/html/config/config.php && command -v php >/dev/null')
        except subprocess.CalledProcessError:
            continue
        apps.append(cid)
    if len(apps) != 1:
        raise SystemExit(f'Found {len(apps)} matching Nextcloud backends. No occ commands executed.')
    return apps[0]


def main():
    rows = [json.loads(line) for line in docker('ps', '--format', '{{json .}}').splitlines()]
    candidates = select(rows)
    if len(candidates) != 1:
        raise SystemExit(f'Expected one container publishing 8080, found {len(candidates)}')
    cid = resolve(rows, candidates[0])
    row = next(r for r in rows if r['ID'] == cid)
    uid = docker('exec', cid, 'stat', '-Lc', '%u', '/var/www/html/config/config.php')
    if not uid.isdecimal() or int(uid) == 0:
        raise SystemExit('Check config.php ownership before running occ. No occ commands executed.')
    print('Nextcloud', row['Names'], row['Image'], 'config owner UID', uid, flush=True)
    mounts = docker('inspect', '--format', '{{range .Mounts}}{{println .Type .Destination .RW}}{{end}}', cid)
    print('mounts (type, container destination, writable)', mounts, sep='\n', flush=True)

    def run(*args):
        return docker('exec', '-u', uid, cid, 'php', *args)

    def occ(*args):
        return run('/var/www/html/occ', *args)

    status = json.loads(occ('status', '--output=json'))
    print({k: status.get(k) for k in ('versionstring', 'maintenance', 'needsDbUpgrade')})
    apps = json.loads(occ('app:list', '--output=json'))
    for app in ('user_oidc', 'files_external', 'groupfolders', 'user_ldap'):
        print(app, apps['enabled'].get(app, 'disabled' if app in apps['disabled'] else 'absent'))
    cfg = json.loads(occ('config:list', 'system', '--output=json'))['system']
    for k in ('trusted_domains', 'trusted_proxies', 'overwritehost', 'overwriteprotocol',
              'overwritecondaddr', 'dbtype'):
        print(k, cfg.get(k))
    print('datadirectory', occ('config:system:get', 'datadirectory'))
    print('objectstore configured', bool(cfg.get('objectstore') or cfg.get('objectstore_multibucket')))
    print('user counts', occ('user:report'))
    if 'files_external' in apps['enabled']:
        print('global external mounts', len(json.loads(occ('files_external:list', '--output=json'))))
    print('issuer DNS', run('-r', 'echo gethostbyname("idp.lab.apple1ab.site");'))
    print('issuer HTTPS', run('-r', '''
        $url="https://idp.lab.apple1ab.site/realms/lab-candidate";
        $ctx=stream_context_create(["http"=>["timeout"=>5,"follow_location"=>0]]);
        $info=json_decode(@file_get_contents($url."/.well-known/openid-configuration",false,$ctx),true);
        echo (($info["issuer"]??"")===$url)?"ok":"failed";
    '''))


if __name__ == '__main__':
    try:
        main()
    except (subprocess.SubprocessError, json.JSONDecodeError, KeyError) as err:
        sys.exit(f'Inventory incomplete ({type(err).__name__}). No configuration changes requested.')
