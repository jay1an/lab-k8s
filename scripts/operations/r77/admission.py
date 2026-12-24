"""Invariants for first sign-in. No Coder user-write token or public sign-up."""
from copy import deepcopy
import http.client
import json
from pathlib import Path
import sys

OPS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OPS))
import coder_read_renew
from release_bundle import k, require
from authority import CLIENT, REALM

CODER = 'lab-coder-official'
DOMAIN = '@users.coder.invalid'
ISSUER = 'https://idp.lab.apple1ab.site/realms/lab-candidate'
SIGNUPS = '--oidc-allow-signups='


def get(*args):
    return json.loads(k('get', *args, '-o', 'json'))


def coder_flags(template):
    container, = template['spec']['containers']
    args = container['args']
    fixed = ['--disable-password-auth', '--external-auth-github-default-provider-enable=false',
             '--oauth2-github-default-provider-enable=false', '--oidc-issuer-url='+ISSUER,
             '--oidc-email-domain='+DOMAIN[1:], '--oidc-client-id=coder', '--oidc-scopes=openid,profile,email']
    for flag in fixed:
        require([a for a in args if a.partition('=')[0]==flag.partition('=')[0]] == [flag],
                'unexpected Coder '+flag.partition('=')[0])
    require(not any(a.startswith('--oidc-ignore-email-verified') for a in args), 'verified address is required')
    require({entry['name'] for entry in container['env'] if entry['name'].startswith('CODER_OIDC_')}
            == {'CODER_OIDC_CLIENT_SECRET'}, 'review OIDC overrides')
    option, = [a for a in args if a.startswith(SIGNUPS)]
    require(option in (SIGNUPS+'false', SIGNUPS+'true'), 'unknown login setting')
    return option.endswith('true')


def setting(original, enable):
    before = coder_flags(original)
    candidate = deepcopy(original)
    args = candidate['spec']['containers'][0]['args']
    args[args.index(SIGNUPS+str(before).lower())] = SIGNUPS+str(enable).lower()
    require(coder_flags(candidate)==enable, 'unexpected authentication setting')
    return candidate


def enrollment_boundary(api):
    realm = api('GET', REALM)
    require(realm['enabled'] and not realm['registrationAllowed'] and not realm['duplicateEmailsAllowed']
            and not realm['registrationEmailAsUsername'] and not realm['editUsernameAllowed']
            and not realm.get('smtpServer') and not realm.get('adminEventsDetailsEnabled')
            and realm.get('passwordPolicy')=='length(5)', 'review realm registration or password policy')
    require(not api('GET', REALM+'/identity-provider/instances') and not api(
        'GET', REALM+'/components?type=org.keycloak.storage.UserStorageProvider'), 'unexpected third party identity source')
    require(realm['defaultLocale']=='zh-CN' and set(realm['supportedLocales'])=={'zh-CN','en'},
            'review login languages')
    client, = api('GET', REALM+'/clients?clientId=coder')
    require(client['enabled'] and not client['publicClient'] and client['standardFlowEnabled']
            and not client['directAccessGrantsEnabled'] and not client['serviceAccountsEnabled'],
            'review Coder authentication client')


def coder_read(path):
    """Only the original read credential is used here and remains read-only."""
    _, token = coder_read_renew.metadata()
    ip = get('svc', 'coder', '-n', CODER)['spec']['clusterIP']
    conn = http.client.HTTPConnection(ip, 3000, timeout=10)
    try:
        conn.request('GET', '/api/v2/'+path, headers={'Coder-Session-Token': token})
        response = conn.getresponse()
        require(response.status==200, 'Coder read check failed')
        return json.load(response)
    finally:
        conn.close()


def roster(api, *, strict=False):
    """Before changing the flag there must be no previously unadmitted lab
    users. After launch, unmatched identities are expected until first login.
    A matching email alone is never sufficient to assign or change a quota.
    """
    users = api('GET', REALM+'/users?max=1000')
    listing = coder_read('users?limit=1000')
    require(0<len(users)<1000 and len(listing['users'])==listing['count'], 'review roster pagination')
    existing = {u['email'].casefold():u for u in listing['users']}
    require(len(existing)==listing['count'], 'duplicate Coder identity')
    addresses = set()
    for user in users:
        if not user.get('enabled') or user['username']=='service-account-'+CLIENT:
            continue
        key = user.get('email','').casefold()
        require(key.endswith(DOMAIN) and user.get('emailVerified') and key not in addresses, 'unexpected realm identity')
        addresses.add(key)
        match = existing.get(key)
        if match is None and not strict:
            require(key.startswith('m-'), 'unexpected unbound lab identity')
            continue
        require(match and match['login_type']=='oidc' and match['username']==user['username'],
                'review unmatched or mismatched identities')
    require(addresses, 'empty lab roster')
    print('PASS closed registration, verified domain, checked identities', len(addresses))
    return {u['id']: (u['username'],u['login_type']) for u in listing['users']}


def stable_workspaces():
    listing = coder_read('workspaces?limit=1000')
    rows = listing.get('workspaces') or []
    require(listing['count']==len(rows), 'review workspace pagination')
    require(all(row['latest_build']['status'] in ('running','stopped') for row in rows),
            'wait for current workspace transitions')
    for kind in ('jobs','pods'):
        require(not get(kind,'-A','-l','lab.example/training-id')['items'], 'wait for GPU tasks to finish')
    running = {pod['metadata']['uid'] for pod in get('pods','-A')['items']
               if pod['metadata']['name'].startswith('coder-') and pod['metadata']['namespace']!=CODER
               and pod['status']['phase']=='Running'}
    print('PASS no active training or build transitions, running workspace pods',len(running))
    return {row['id']:row['latest_build']['id'] for row in rows}, running
