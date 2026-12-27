"""Change only the Nextcloud client's session notification address."""

from copy import deepcopy
import json
from uuid import UUID

from member_contract import REALM
from . import BACKCHANNEL, SERVICE, logout_attributes


def read(api, service=SERVICE):
    (alias,) = api('GET', REALM + '/clients?clientId=nextcloud')
    path = REALM + '/clients/' + str(UUID(alias['id']))
    client = api('GET', path)
    if alias['id'] != client['id']:
        raise ValueError('unexpected Cloud identity reference')
    check(client, service)
    return path, client


def check(client, service):
    if (
        client['clientId'] != 'nextcloud'
        or not client['enabled']
        or client['protocol'] != 'openid-connect'
        or client['publicClient']
        or client['frontchannelLogout']
        or client.get('adminUrl')
    ):
        raise ValueError('unexpected Cloud identity client')
    attrs = client['attributes']
    for name, value in logout_attributes(service).items():
        if name == BACKCHANNEL and name not in attrs:
            continue
        if attrs.get(name) != value:
            raise ValueError('different Cloud session settings')
    if service == SERVICE and (
        client['redirectUris'] != ['https://cloud.lab.apple1ab.site/apps/user_oidc/code']
        or attrs.get('pkce.code.challenge.method') != 'S256'
        or client['directAccessGrantsEnabled']
        or client['fullScopeAllowed']
    ):
        raise ValueError('unexpected live Cloud login profile')


def desired(client, enabled, service=SERVICE):
    check(client, service)
    result = deepcopy(client)
    attrs = result['attributes']
    if enabled:
        attrs[BACKCHANNEL] = logout_attributes(service)[BACKCHANNEL]
    else:
        attrs.pop(BACKCHANNEL, None)
    return result


def transition(api, path, before, *, enabled, service=SERVICE):
    after = desired(before, enabled, service)
    if path != REALM + '/clients/' + str(UUID(before['id'])) or api('GET', path) != before:
        raise RuntimeError('identity client changed during rollout')
    if before == after:
        return before
    # Keycloak merges attributes. Omission keeps the old value, explicit
    # null removes it. Send only this attribute, never a masked secret.
    value = after['attributes'].get(BACKCHANNEL)
    payload = {'clientId': 'nextcloud', 'attributes': {BACKCHANNEL: value}}
    api('PUT', path, json.dumps(payload))
    if api('GET', path) != after:
        raise RuntimeError('Cloud client readback did not match the intended configuration')
    return after
