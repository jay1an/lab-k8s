"""Read-only inventory for the host terminal. Do not print credentials or user names."""
import json
import subprocess


def docker(*args):
    return subprocess.check_output(['sudo', '/usr/bin/docker', *args],
                                   text=True, timeout=60).strip()


def select(rows):
    return [row['ID'] for row in rows if any(
        part.strip().split('->')[0].endswith(':8080') and '->' in part
        for part in row['Ports'].split(','))]


def main():
    rows = [json.loads(line) for line in docker('ps', '--format', '{{json .}}').splitlines()]
    candidates = select(rows)
    if len(candidates) != 1:
        raise SystemExit(f'Expected one container publishing 8080, found {len(candidates)}')
    cid, = candidates
    row = next(r for r in rows if r['ID'] == cid)
    print('backend', row['Names'], row['Image'], row['Ports'], flush=True)
    mounts = docker('inspect', '--format', '{{range .Mounts}}{{println .Type .Destination .RW}}{{end}}', cid)
    print('mounts (type, container destination, writable)', mounts, sep='\n', flush=True)

    def run(*args):
        return docker('exec', '-u', 'www-data', cid, 'php', *args)

    def occ(*args):
        return run('/var/www/html/occ', *args)

    status = json.loads(occ('status', '--output=json'))
    print({k: status.get(k) for k in ('versionstring', 'maintenance', 'needsDbUpgrade')})
    apps = json.loads(occ('app:list', '--output=json'))
    for app in ('user_oidc', 'files_external', 'groupfolders', 'user_ldap'):
        print(app, apps['enabled'].get(app, 'disabled' if app in apps['disabled'] else 'absent'))
    cfg = json.loads(occ('config:list', 'system', '--output=json'))['system']
    for k in ('trusted_domains', 'trusted_proxies', 'overwritehost', 'overwriteprotocol',
              'overwritecondaddr', 'datadirectory', 'dbtype'):
        print(k, cfg.get(k))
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
    main()
