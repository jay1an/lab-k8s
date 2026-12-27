"""No network. Model the merge semantics of the lab OIDC client."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from cloud_sessions import BACKCHANNEL, OFFLINE, REQUIRE_SID, SERVICE, PATH, logout_attributes
from cloud_sessions.client import desired, read, transition
from member_contract import REALM


class Directory:
    def __init__(self):
        self.document = {
            'id': str(uuid.uuid4()),
            'clientId': 'nextcloud',
            'protocol': 'openid-connect',
            'enabled': True,
            'secret': '******',
            'publicClient': False,
            'frontchannelLogout': False,
            'directAccessGrantsEnabled': False,
            'fullScopeAllowed': False,
            'attributes': {OFFLINE: 'false', REQUIRE_SID: 'true', 'pkce.code.challenge.method': 'S256'},
            'redirectUris': ['https://cloud.lab.apple1ab.site/apps/user_oidc/code'],
            'protocolMappers': [{'name': 'example'}],
        }
        self.path = REALM + '/clients/' + self.document['id']
        self.sent = []

    def __call__(self, method, path, body=None):
        if (method, path) == ('GET', REALM + '/clients?clientId=nextcloud'):
            return [{'id': self.document['id']}]
        if path != self.path:
            raise AssertionError('unexpected target')
        if method == 'GET':
            return deepcopy(self.document)
        if method != 'PUT':
            raise AssertionError('unexpected operation')
        payload = json.loads(body)
        self.sent.append(payload)
        for name, value in payload['attributes'].items():
            if value is None:
                self.document['attributes'].pop(name)
            else:
                self.document['attributes'][name] = value


class TestClient(unittest.TestCase):
    def test_only_one_key_roundtrip_no_credentials(self):
        api = Directory()
        path, before = read(api)
        enabled = transition(api, path, before, enabled=True)
        self.assertEqual(enabled, desired(before, True))
        transition(api, path, enabled, enabled=True)
        restored = transition(api, path, enabled, enabled=False)
        self.assertEqual(restored, before)
        self.assertEqual(
            api.sent,
            [
                {'clientId': 'nextcloud', 'attributes': {BACKCHANNEL: value}}
                for value in (SERVICE + PATH, None)
            ],
        )

    def test_out_of_band_edit_blocks_write(self):
        api = Directory()
        path, initial = read(api)
        api.document['protocolMappers'].clear()
        with self.assertRaises(RuntimeError):
            transition(api, path, initial, enabled=True)
        self.assertFalse(api.sent)

    def test_only_recognized_profile_and_not_a_custom_notification(self):
        for delta in (
            {REQUIRE_SID: 'false'},
            {OFFLINE: 'true'},
            {BACKCHANNEL: ''},
            {BACKCHANNEL: 'https://example.invalid/logout'},
            {'pkce.code.challenge.method': 'plain'},
        ):
            api = Directory()
            api.document['attributes'].update(delta)
            with self.assertRaises(ValueError):
                read(api)
        for name in ('publicClient', 'frontchannelLogout', 'directAccessGrantsEnabled', 'fullScopeAllowed'):
            api = Directory()
            api.document[name] = True
            with self.assertRaises(ValueError):
                read(api)

    def test_fixture_stays_loopback(self):
        for bad in (
            'http://127.0.0.1',
            'http://127.0.0.1:8080/path',
            'https://example.invalid',
            SERVICE + '/',
        ):
            with self.assertRaises(ValueError):
                logout_attributes(bad)
        self.assertEqual(
            logout_attributes('http://127.0.0.1:8888')[BACKCHANNEL], 'http://127.0.0.1:8888' + PATH
        )
