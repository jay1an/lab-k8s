"""Exercise member release boundaries with local data only."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations/r77'))
import admission
import mounts
import release_bundle as bundle


class MemberRelease(unittest.TestCase):
    def setUp(self):
        self.container = dict(name='lab-policy', image='local/app@sha256:'+'a'*64, imagePullPolicy='Never',
                              env=[], volumeMounts=[],
                              securityContext=dict(allowPrivilegeEscalation=False, readOnlyRootFilesystem=True))
        self.template = dict(metadata={}, spec=dict(volumes=[], containers=[self.container],
                             securityContext=dict(runAsNonRoot=True, runAsUser=1000, runAsGroup=1000)))

    def test_credentials_only_on_main_service(self):
        original = deepcopy(self.template)
        mounts.member_mount(self.template, True, change=True)
        mounts.member_mount(self.template, True)
        self.assertEqual(self.container['volumeMounts'], [mounts.MOUNT])
        self.assertTrue(mounts.MOUNT['readOnly'])
        self.assertEqual(self.template['spec']['volumes'], [mounts.VOLUME])
        copied = deepcopy(self.template)
        copied['spec']['initContainers'] = [dict(volumeMounts=[mounts.MOUNT])]
        with self.assertRaises(ValueError):
            mounts.member_mount(copied, True)
        mounts.member_mount(self.template, False, change=True)
        self.assertEqual(self.template, original)
        self.container['env'].append(dict(name='LAB_POLICY_MEMBER_TEST_ORIGIN'))
        with self.assertRaises(ValueError):
            mounts.member_mount(self.template, False)

    def test_upgrading_keeps_previous_mount_order(self):
        def build(source):
            data = b'\x7fELF\x02\x01' + bytes(12) + b'>\0' + source
            return bundle.Release('lab-policy', 'lab-policy', data, bundle.sha(data))

        previous = build(b'old').template(self.template)
        container = previous['spec']['containers'][0]
        container['volumeMounts'].append(dict(name='academic', mountPath='/etc/lab-academic', readOnly=True))
        updated = build(b'new').template(previous)
        self.assertEqual(updated['spec']['containers'], previous['spec']['containers'])
        mounts.member_mount(updated, True, change=True)
        restored = build(b'old').template(updated)
        mounts.member_mount(restored, False, change=True)
        self.assertEqual(restored, previous)
        container['volumeMounts'][0]['readOnly'] = False
        with self.assertRaises(RuntimeError):
            build(b'new').template(previous)

    def test_only_coder_first_login_changes(self):
        self.container['args'] = [
            '--disable-password-auth', '--external-auth-github-default-provider-enable=false',
            '--oauth2-github-default-provider-enable=false', '--oidc-issuer-url='+admission.ISSUER,
            '--oidc-email-domain=users.coder.invalid', '--oidc-client-id=coder',
            '--oidc-scopes=openid,profile,email', '--oidc-allow-signups=false',
        ]
        self.container['env'] = [dict(name='CODER_OIDC_CLIENT_SECRET')]
        enabled = admission.setting(self.template, True)
        self.assertTrue(admission.coder_flags(enabled))
        self.assertFalse(admission.coder_flags(self.template))
        self.assertEqual(admission.setting(enabled, False), self.template)
        self.container['args'].append('--oidc-email-domain=external.invalid')
        with self.assertRaises(RuntimeError):
            admission.setting(self.template, True)

    def test_only_lab_workload_pair(self):
        egress, ingress = mounts.network()
        for source, dest, direction, peer in [(egress, ingress, 'egress', 'to'), (ingress, egress, 'ingress', 'from')]:
            link, = source['spec'][direction]
            self.assertEqual(link['ports'], [dict(port=8080, protocol='TCP')])
            remote, = link[peer]
            self.assertEqual(remote['podSelector'], dest['spec']['podSelector'])
            self.assertEqual(remote['namespaceSelector']['matchLabels'],
                             {'kubernetes.io/metadata.name': dest['metadata']['namespace']})
