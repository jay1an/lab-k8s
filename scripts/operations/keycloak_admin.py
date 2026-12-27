"""Operator-only connection to the lab Keycloak admin API.

Web requests and background consumers use their own limited service accounts.
This client loads credentials into memory on demand and never logs bodies.
"""

import base64
import http.client
import ipaddress
import json
from urllib.parse import urlencode

from release_bundle import context, k, require

NAMESPACE = 'lab-idp-candidate'


def resource(kind, name):
    return json.loads(k('--request-timeout=10s', '-n', NAMESPACE, 'get', kind, name, '-o', 'json'))


def admin_api():
    require(k('config', 'current-context') == context, 'unexpected Keycloak operator context')
    service = resource('service', 'keycloak')['spec']
    host = service['clusterIP']
    require(
        service['type'] == 'ClusterIP'
        and ipaddress.ip_address(host).is_private
        and any(p['port'] == 8080 and p['protocol'] == 'TCP' for p in service['ports']),
        'expected the internal Keycloak service',
    )
    credentials = resource('secret', 'lab-idp-admin')['data']
    form = urlencode(
        dict(
            client_id='admin-cli',
            grant_type='password',
            **{
                key: base64.b64decode(credentials[key], validate=True).decode()
                for key in ('username', 'password')
            },
        )
    )

    def request(method, path, headers, body=None):
        conn = http.client.HTTPConnection(host, 8080, timeout=12)
        try:
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            if response.status not in (200, 201, 204):
                raise RuntimeError(f'Keycloak {method} returned HTTP {response.status}')
            raw = response.read()
            return json.loads(raw) if raw else None
        finally:
            conn.close()

    auth = request(
        'POST',
        '/realms/master/protocol/openid-connect/token',
        {'Content-Type': 'application/x-www-form-urlencoded'},
        form,
    )
    headers = {'Authorization': 'Bearer ' + auth['access_token'], 'Content-Type': 'application/json'}

    def call(method, path, body=None):
        return request(method, path, headers, body)

    return call
