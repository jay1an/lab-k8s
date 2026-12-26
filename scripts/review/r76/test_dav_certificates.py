"""Local certificate chains and projected metadata only."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import dav_tls
from lab_health import dav


class Inventory:
    def __init__(self, endpoint):
        e = endpoint
        self.ns = [[e.namespace, e.sid, e.generation, 'ready', 'projects', '']]
        self.svc = [[e.namespace, e.name, e.sid, 'ClusterIP', '8443', 'lab-exchange-dav']]
        if e.projects_only:
            self.ns = [[e.namespace, '', '', '', 'projects-only', e.sid]]

    def rows(self, name, fields, *args):
        return {'namespaces': self.ns, 'svc': self.svc}[name]


class Certificates(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory()
        self.addCleanup(private.cleanup)
        self.target = Path(private.name)
        self.now = datetime.now(timezone.utc)
        self.endpoint = dav.Endpoint('coder-u-11111111-2222-3333-4444-555555555555', 'a' * 32, '1')
        self.kube = Inventory(self.endpoint)
        self.folder = self.target / 'r50-legacy' / 'dav-tls'
        self.folder.parent.mkdir()
        self.issue(self.folder)

    def issue(self, folder):
        files = dav_tls.issue(self.endpoint.sid, self.endpoint.namespace)
        # The daily check can run with only the public files.
        del files['tls.key']
        dav_tls.initialize(folder, files)

    def check(self, days=0):
        (result,) = dav.certificates(self.kube, target=self.target, at=self.now + timedelta(days=days))
        self.assertNotIn(self.endpoint.sid, result.detail)
        self.assertNotIn(self.endpoint.namespace, result.detail)
        return result.status

    def test_chain_expiry_and_matching_fingerprint(self):
        self.assertEqual(self.check(), 'ok')
        self.assertEqual(self.check(70), 'warn')
        with self.assertRaises(dav.subprocess.CalledProcessError):
            self.check(91)
        fingerprint = dav.certificate(self.folder / 'tls.crt')
        for value in [fingerprint, 'c' * 64, None]:
            with patch.object(dav, 'connections', return_value=[value]):
                _, result = dav.certificates(self.kube, target=self.target, connect=True)
                self.assertEqual(result.status, 'ok' if value == fingerprint else 'fail')

    def test_no_legacy_fallback_on_current_binding(self):
        self.kube.ns[0][2] = '2'
        with self.assertRaises(ValueError):
            self.check()
        self.kube = Inventory(dav.Endpoint(self.endpoint.namespace, self.endpoint.sid, '1', True))
        with self.assertRaises(ValueError):
            self.check()
        path = self.target / 'r79-operator' / 'private' / ('projects-' + self.endpoint.sid)
        path.parent.mkdir(parents=True)
        self.issue(path)
        self.assertEqual(self.check(), 'ok')
        (path / 'ca.pem').write_bytes((self.folder / 'ca.pem').read_bytes())
        with self.assertRaises(dav.subprocess.CalledProcessError):
            self.check()

    def test_no_probe_for_unknown_services(self):
        a, b = self.kube.ns[0], self.kube.svc[0]
        for namespaces, services in [
            ([], [b]),
            ([a], []),
            ([a], [b, b]),
            ([a], [b[:3] + ['NodePort'] + b[4:]]),
            ([a[:3] + ['revoked', 'none', '']], [b]),
        ]:
            self.kube.ns, self.kube.svc = namespaces, services
            with patch.object(dav, 'connections') as probe, self.assertRaises(ValueError):
                list(dav.certificates(self.kube, target=self.target, connect=True))
            probe.assert_not_called()
        self.kube.ns, self.kube.svc = [], []
        self.assertEqual(self.check(), 'ok')

    def test_duplicate_or_replaced_receipt(self):
        second = self.target / 'r50-other' / 'dav-tls'
        second.parent.mkdir()
        self.issue(second)
        with self.assertRaises(ValueError):
            self.check()
        (second / 'tls.crt').unlink()
        (self.folder / 'tls.crt').write_text('not a certificate')
        with self.assertRaises((ValueError, dav.subprocess.CalledProcessError)):
            self.check()
