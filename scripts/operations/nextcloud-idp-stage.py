"""Inspect or stage the disabled Nextcloud client in the existing lab realm."""
import argparse
import base64
import http.client
import json
from pathlib import Path
import subprocess
from urllib.parse import urlencode

CONFIG = Path(__file__).resolve().parents[2] / 'deploy/coder-candidate/r45'
REALM = '/admin/realms/lab-candidate'


def resource(kind, name):
    return json.loads(subprocess.check_output([
        'kubectl', '--request-timeout=10s', '-n', 'lab-idp-candidate',
        'get', kind, name, '-o', 'json']))


def fixture(name):
    return json.loads((CONFIG / ('keycloak-nextcloud-' + name + '.json')).read_text())


def admin_api():
    host = resource('service', 'keycloak')['spec']['clusterIP']
    credentials = resource('secret', 'lab-idp-admin')['data']
    form = urlencode(dict(client_id='admin-cli', grant_type='password',
                          **{k: base64.b64decode(credentials[k]).decode()
                             for k in ('username', 'password')}))
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}

    def call(method, path, body=None):
        conn = http.client.HTTPConnection(host, 8080, timeout=12)
        try:
            conn.request(method, path, body, headers)
            res = conn.getresponse()
            if res.status not in (200, 201, 204):
                raise RuntimeError(f'{method} {path}: {res.status}')
            raw = res.read()
            return json.loads(raw) if raw else None
        finally:
            conn.close()

    auth = call('POST', '/realms/master/protocol/openid-connect/token', form)
    headers = {'Authorization': 'Bearer ' + auth['access_token'],
               'Content-Type': 'application/json'}

    return call


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', action='store_true')
    args = parser.parse_args()
    call = admin_api()

    def clients():
        return {c['clientId']: c for c in call('GET', REALM + '/clients')}

    def groups():
        return {g['path'] for g in call('GET', REALM + '/groups?max=1000')}

    before = clients()
    existing = groups()
    print('clients', sorted(before), 'groups', sorted(existing))
    print('enabled users', call('GET', REALM + '/users/count?enabled=true'))
    if not args.stage:
        if 'nextcloud' in before:
            nc = before['nextcloud']
            print('Nextcloud enabled', nc['enabled'], 'callbacks', nc.get('redirectUris', []))
            expected = {g['path'] for g in fixture('groups')}
            for g in call('GET', REALM + '/groups?max=1000'):
                if g['path'] in expected:
                    print(g['path'], 'has members', bool(call('GET', REALM + '/groups/' + g['id'] + '/members?max=1')))
        return
    client = fixture('client')
    # The live installation must establish its exact callback before activation.
    client.update(enabled=False, redirectUris=[], protocolMappers=[fixture('group-mapper')])
    if 'nextcloud' in before:
        raise SystemExit('Existing Nextcloud client left untouched. Inspect before continuing.')
    for group in fixture('groups'):
        if group['path'] not in existing:
            call('POST', REALM + '/groups', json.dumps({'name': group['name']}))
    call('POST', REALM + '/clients', json.dumps(client))
    after = clients()
    created = after.pop('nextcloud')
    if before != after:
        raise SystemExit('Other clients changed during staging. Inspect before activation.')
    for key in ('enabled', 'publicClient', 'redirectUris', 'webOrigins',
                'directAccessGrantsEnabled', 'fullScopeAllowed', 'standardFlowEnabled'):
        if created.get(key) != client[key]:
            raise SystemExit('Check client field ' + key)
    if created['attributes'].get('pkce.code.challenge.method') != 'S256':
        raise SystemExit('Check PKCE')
    mapper = client['protocolMappers'][0]
    if not any(all(m.get(k) == mapper[k] for k in ('name', 'protocolMapper', 'config'))
               for m in created.get('protocolMappers', [])):
        raise SystemExit('Check group mapper')
    if not all(g['path'] in groups() for g in fixture('groups')):
        raise SystemExit('Missing groups')
    print('Verified disabled client, no callbacks, S256, full group paths and unchanged prior clients.')


if __name__ == '__main__':
    main()
