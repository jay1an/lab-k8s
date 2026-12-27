"""No network. Model the merge semantics of the lab OIDC client."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
import uuid
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
from cloud_sessions import BACKCHANNEL, OFFLINE, REQUIRE_SID, SERVICE, PATH, logout_attributes
from cloud_sessions import network, rollout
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

    def test_keycloak_only_materializes_multivalued_for_oidc_groups_after_login(self):
        api = Directory()
        mapper = api.document['protocolMappers'][0]
        mapper.update(
            protocol='openid-connect',
            protocolMapper='oidc-group-membership-mapper',
            config={'claim.name': 'groups', 'full.path': 'true'},
        )
        path, original = read(api)
        mapper['config']['multivalued'] = 'true'
        self.assertEqual(read(api)[1], original)
        active = transition(api, path, original, enabled=True)
        del mapper['config']['multivalued']
        self.assertEqual(read(api)[1], active)
        mapper['config']['full.path'] = 'false'
        with self.assertRaises(RuntimeError):
            transition(api, path, active, enabled=False)
        self.assertEqual(len(api.sent), 1)

    def test_another_mapper_or_different_multivalued_remains_observable(self):
        for kind, value in [('oidc-group-membership-mapper', 'false'), ('another-mapper', 'true')]:
            api = Directory()
            mapper = api.document['protocolMappers'][0]
            mapper.update(protocol='openid-connect', protocolMapper=kind, config={'claim.name': 'groups'})
            path, original = read(api)
            mapper['config']['multivalued'] = value
            with self.assertRaises(RuntimeError):
                transition(api, path, original, enabled=True)
            self.assertFalse(api.sent)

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


class Part:
    def __init__(self, name):
        self.name = name
        self.present = False
        self.prepare = 0

    def current(self):
        return self.present

    def install(self, dry=False):
        if dry:
            self.prepare += 1
        else:
            self.present = True

    def remove(self):
        self.present = False


class TestRollout(unittest.TestCase):
    def setUp(self):
        self.api = Directory()
        self.before = deepcopy(self.api.document)
        self.parts = [Part(name) for name in ('setting', 'ingress', 'egress')]
        for module, name, value in (
            (network, 'check_servers', ('server',)),
            (network, 'rules', self.parts[1:]),
            (rollout.application, 'Setting', self.parts[0]),
            (rollout.application, 'verify', None),
        ):
            patcher = patch.object(module, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def change(self, action, verify=None, api=None):
        def ready():
            self.assertIn(BACKCHANNEL, self.api.document['attributes'])
            self.assertTrue(all(p.current() for p in self.parts))
            if verify:
                verify()

        rollout.change(action, ready, api_factory=lambda: api or self.api)

    def assertOriginal(self):
        self.assertEqual(self.api.document, self.before)
        self.assertFalse(any(p.current() for p in self.parts))

    def test_unchanged_dry_run_apply_verify_again_and_explicit_removal(self):
        self.change('check')
        self.assertOriginal()
        self.assertEqual([p.prepare for p in self.parts], [0, 1, 1])
        for step in ('apply', 'apply', 'verify'):
            self.change(step)
        self.assertEqual(len(self.api.sent), 1)
        self.change('rollback')
        self.change('rollback')
        self.assertEqual(len(self.api.sent), 2)
        self.assertOriginal()

    def test_staging_failure_before_activation_preserves_existing_setting(self):
        self.parts[0].install()
        self.parts[2].install = Mock(side_effect=lambda dry=False: None if dry else self.fail('staging'))
        with self.assertRaisesRegex(AssertionError, 'staging'):
            self.change('apply')
        self.assertEqual([p.current() for p in self.parts], [True, False, False])
        self.assertFalse(self.api.sent)

    def test_lost_success_response_rolls_back(self):
        def uncertain(*args):
            value = self.api(*args)
            if args[0] == 'PUT' and len(self.api.sent) == 1:
                raise TimeoutError
            return value

        with self.assertRaises(TimeoutError):
            self.change('apply', api=uncertain)
        self.assertOriginal()

    def test_rejected_qa_reverts_new_route_but_never_disables_existing_route(self):
        failed = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            self.change('apply', failed)
        self.assertOriginal()
        self.change('apply')
        live = deepcopy(self.api.document)
        with self.assertRaises(TimeoutError):
            self.change('verify', failed)
        self.assertEqual(self.api.document, live)
        self.assertTrue(all(p.current() for p in self.parts))

    def test_missing_ack_for_disable_keeps_receiver_available(self):
        def cannot_disable(*args):
            if args[0] == 'PUT' and self.api.sent:
                raise RuntimeError('disable interrupted')
            return self.api(*args)

        with self.assertRaisesRegex(RuntimeError, 'disable interrupted'):
            self.change('apply', Mock(side_effect=TimeoutError), cannot_disable)
        self.assertTrue(all(p.current() for p in self.parts))
        self.change('rollback')
        self.assertOriginal()

    def test_concurrent_callback_change_cannot_be_overwritten(self):
        def changed():
            self.api.document['protocolMappers'] = []

        with self.assertRaisesRegex(RuntimeError, 'changed independently'):
            self.change('apply', changed)
        self.assertEqual(self.api.document['protocolMappers'], [])
        self.assertEqual(len(self.api.sent), 1)
        self.assertTrue(all(p.current() for p in self.parts))

    def test_no_implicit_activation_on_verify(self):
        with self.assertRaisesRegex(RuntimeError, 'not active'):
            self.change('verify')
        self.assertOriginal()


class TestNetwork(unittest.TestCase):
    def test_exact_pairs_of_pod_and_namespace_selectors(self):
        ingress, egress = network.rules()
        for rule, key, label, ns in (
            (ingress, 'from', network.IDP_LABEL, network.IDP),
            (egress, 'to', network.INSTANCE, network.CLOUD),
        ):
            doc = rule.document()
            (policy,) = doc['spec'][rule.direction.lower()]
            self.assertEqual(policy['ports'], [{'protocol': 'TCP', 'port': 8080}])
            (pair,) = policy[key]
            self.assertEqual(
                pair,
                {
                    'podSelector': {'matchLabels': label},
                    'namespaceSelector': {'matchLabels': {'kubernetes.io/metadata.name': ns}},
                },
            )
            altered = deepcopy(doc)
            altered['spec'][rule.direction.lower()][0][key] = [{'namespaceSelector': {}}]
            with self.assertRaises(RuntimeError):
                rule.checked(altered)

    def test_remove_checks_server_identity_and_revision(self):
        rule = network.rules()[0]
        doc = rule.document()
        details = dict(uid='object-1', resourceVersion='29')
        doc['metadata'].update(details)
        response = json.dumps({'status': 'Success', 'details': dict(uid='object-1', name=network.NAME)})
        with (
            patch.object(network, 'get', return_value=doc),
            patch.object(network, 'k', return_value=response) as call,
        ):
            rule.remove()
            self.assertEqual(call.call_args.args[0], 'delete')
            self.assertEqual(call.call_args.kwargs['obj']['preconditions'], details)
