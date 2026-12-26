"""A bounded, recoverable rotation of one DAV service. No student data or credentials."""

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import sys
import tempfile
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from student_control import OPS, check, private

sys.path.insert(0, str(OPS))
import dav_tls
from lab_health import dav

NAMES = ('ca.pem', 'tls.crt', 'tls.key')


def sync(folder):
    descriptor = os.open(folder, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def save(path, data, *, replace):
    # Stage outside the identity directory: a stale temp file must not render
    # a previously complete identity unusable after power loss.
    parent = path.parent.parent if replace else path.parent
    with tempfile.TemporaryDirectory(prefix='.renew-', dir=parent) as temp:
        scratch = Path(temp) / 'part'
        with scratch.open('xb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(data.encode('ascii'))
            stream.flush()
            os.fsync(stream.fileno())
        if not replace:
            check(not path.exists() and not path.is_symlink(), 'pending')
        os.replace(scratch, path)
        sync(path.parent)


def verify_pair(endpoint, files):
    """Validate both sides, including an old identity captured before the operation."""
    check(set(files) == set(NAMES))
    ca, leaf, key = (files[name].encode('ascii') for name in NAMES)
    issuer = x509.load_pem_x509_certificate(ca)
    server = x509.load_pem_x509_certificate(leaf)
    private_key = serialization.load_pem_private_key(key, password=None)
    server.verify_directly_issued_by(issuer)
    issuer.verify_directly_issued_by(issuer)
    dns = x509.DNSName(endpoint.host)
    constraints = issuer.extensions.get_extension_for_class(x509.NameConstraints)
    pem = serialization.Encoding.PEM
    check(
        issuer.subject == x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'R50 ' + endpoint.sid)])
        and issuer.public_bytes(pem) == ca
        and server.public_bytes(pem) == leaf
        and issuer.extensions.get_extension_for_class(x509.BasicConstraints).value
        == x509.BasicConstraints(True, 0)
        and constraints.critical
        and constraints.value == x509.NameConstraints([dns], None)
        and list(server.extensions.get_extension_for_class(x509.SubjectAlternativeName).value) == [dns]
        and private_key.public_key() == server.public_key(),
        'credentials',
    )
    return server.fingerprint(hashes.SHA256()).hex()


def read(path, limit=8192):
    private(path)
    check(0 < path.stat().st_size <= limit, 'credentials')
    return path.read_text(encoding='ascii')


@dataclass(frozen=True, repr=False)
class Rotation:
    endpoint: dav.Endpoint
    binding: dict
    previous: dict
    replacement: dict

    @classmethod
    def load(cls, target):
        path = dav.journal(target)
        private(path.parent, True)
        record = json.loads(read(path, 65536))
        record['endpoint'] = dav.Endpoint(**record['endpoint'])
        return cls(**record)

    @classmethod
    def begin(cls, endpoint, system, target, *, at=None):
        journal = dav.journal(target)
        private(journal.parent, True)
        check(not journal.is_symlink() and not journal.exists(), 'pending')
        folder = dav.receipt_folder(endpoint, target)
        private(folder, True)
        now = int(time.time()) if at is None else at
        receipt = dav.inspect(endpoint, folder, now)
        check(0 < receipt.until - now <= dav.WINDOW * 86400, 'not_due')
        old = {name: read(folder / name) for name in NAMES}
        fresh = {k: v.decode('ascii') for k, v in dav_tls.issue(endpoint.sid, endpoint.namespace).items()}
        check(verify_pair(endpoint, old) == receipt.fingerprint != verify_pair(endpoint, fresh))
        binding = system.preflight(endpoint, old, receipt.fingerprint)
        transaction = cls(endpoint, binding, old, fresh)
        save(journal, json.dumps(asdict(transaction)), replace=False)
        return transaction

    def reconcile(self, system, target, *, rollback=False):
        """Converge only from the two recorded states. Never recover by account name."""
        check(self == self.load(target), 'changed')
        folder = dav.receipt_folder(self.endpoint, target)
        private(folder, True)
        source, desired = (
            (self.replacement, self.previous) if rollback else (self.previous, self.replacement)
        )
        pin = verify_pair(self.endpoint, desired)
        check(verify_pair(self.endpoint, source) != pin)
        for name in NAMES:
            check(read(folder / name) in (source[name], desired[name]), 'changed')
        system.switch(self.endpoint, self.binding, source, desired, pin)
        for name in NAMES:
            path = folder / name
            current = read(path)
            if current != desired[name]:
                check(current == source[name], 'changed')
                save(path, desired[name], replace=True)
        check(dav.inspect(self.endpoint, folder, int(time.time())).fingerprint == pin)
        journal = dav.journal(target)
        check(self == self.load(target), 'changed')
        journal.unlink()
        sync(journal.parent)
