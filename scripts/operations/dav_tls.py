"""Issue an offline service identity restricted to one owner-specific DAV endpoint."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import os
import re
import tempfile

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


def issue(storage_id, namespace):
    if not re.fullmatch('[0-9a-f]{32}', storage_id) or not re.fullmatch(
        r'coder-u-[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}', namespace
    ):
        raise ValueError('unexpected DAV identity')
    name = 'exchange-dav-' + storage_id
    san = x509.DNSName(name + '.' + namespace + '.svc')
    now = datetime.now(timezone.utc)

    def build(cn, key, issuer=None):
        subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, cn)])
        return (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer or subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=90))
        )

    # Do not retain the signing key. Only the scoped leaf key reaches the Pod.
    signer = ec.generate_private_key(ec.SECP256R1())
    key = ec.generate_private_key(ec.SECP256R1())
    ca = (
        build('R50 ' + storage_id, signer)
        .add_extension(x509.BasicConstraints(True, 0), True)
        .add_extension(x509.NameConstraints([san], None), True)
        .sign(signer, hashes.SHA256())
    )
    cert = (
        build(name, key, ca.subject)
        .add_extension(x509.BasicConstraints(False, None), True)
        .add_extension(x509.SubjectAlternativeName([san]), False)
        .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .sign(signer, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    return {
        'ca.pem': ca.public_bytes(pem),
        'tls.crt': cert.public_bytes(pem),
        'tls.key': key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
    }


def initialize(folder, files):
    """Publish one complete generation even if the process dies between writes."""
    with tempfile.TemporaryDirectory(prefix='.issuing-', dir=folder.parent) as staging:
        prepared = Path(staging) / 'identity'
        prepared.mkdir(mode=0o700)
        for name, data in files.items():
            if Path(name).name != name:
                raise ValueError('invalid identity part')
            with (prepared / name).open('xb') as part:
                os.fchmod(part.fileno(), 0o600)
                part.write(data)
                part.flush()
                os.fsync(part.fileno())
        if folder.exists() or folder.is_symlink():
            raise FileExistsError('DAV identity already present')
        prepared.rename(folder)
