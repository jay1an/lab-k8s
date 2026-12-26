"""Configure one non-interactive client for the lab realm. No master grant at runtime."""
import json
import secrets

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from member_contract import CLIENT, GROUP, REALM

SPEC = dict(clientId=CLIENT, protocol='openid-connect', clientAuthenticatorType='client-secret',
            description='Lab portal member registration (managed by R77)',
            enabled=True, publicClient=False, bearerOnly=False, directAccessGrantsEnabled=False,
            serviceAccountsEnabled=True, standardFlowEnabled=False, implicitFlowEnabled=False,
            fullScopeAllowed=False, redirectUris=[], webOrigins=[])


def require(ok, message):
    if not ok:
        raise ValueError(message)


def client_id(api, name):
    matches = api('GET', REALM+'/clients?clientId='+name)
    require(len(matches) == 1 and matches[0]['clientId'] == name, 'expected one '+name+' client')
    return matches[0]['id']


def groups(api):
    rows = api('GET', REALM+'/groups?max=1000')
    require(len(rows) < 1000, 'check group pagination')
    selected = {role: row['id'] for row in rows for role, path in GROUP.items() if row['path'] == path}
    require(len(selected) == 2 and len(set(selected.values())) == 2, 'check academic groups')
    return selected


def provisioner(api, *, create=False):
    """Converge missing bindings only on this exact non-interactive client.

    The client has no realm configuration, impersonation or role assignment scope.
    Restrict the token scope as well as the account role mapping.
    """
    managed = REALM + '/clients/' + client_id(api, 'realm-management')
    resource_id = managed.rsplit('/', 1)[1]
    role = api('GET', managed+'/roles/manage-users')
    require(role['clientRole'] and role['containerId'] == resource_id, 'realm role mismatch')
    if not api('GET', REALM+'/clients?clientId='+CLIENT):
        require(create, 'missing provisioning client')
        api('POST', REALM+'/clients', json.dumps(dict(SPEC, secret=secrets.token_hex(32))))
    client = REALM+'/clients/'+client_id(api, CLIENT)
    current = api('GET', client)
    require(all(current.get(k) == v for k, v in SPEC.items()), 'unexpected provisioning client configuration')
    # Keycloak 26.8 requires the dedicated Admin REST audience.
    scopes = client+'/default-client-scopes'
    if 'kc-admin-api' not in [s['name'] for s in api('GET', scopes)]:
        require(create, 'missing admin audience')
        audience, = [s for s in api('GET', REALM+'/client-scopes') if s['name'] == 'kc-admin-api']
        api('PUT', scopes+'/'+audience['id'])
    service = api('GET', client+'/service-account-user')
    require(service['enabled'] and service['username'] == 'service-account-'+CLIENT, 'service account mismatch')
    user = REALM+'/users/'+service['id']
    for path in (client+'/scope-mappings/clients/', user+'/role-mappings/clients/'):
        binding = path + resource_id
        if not api('GET', binding):
            require(create, 'missing user management role')
            api('POST', binding, json.dumps([role]))
        require([r['id'] for r in api('GET', binding)] == [role['id']], 'unexpected management role')
    require(not api('GET', user+'/groups'), 'service account must not be in lab groups')
    secret = api('GET', client+'/client-secret')['value']
    require(len(secret) >= 32, 'invalid provisioning credential')
    return secret
