"""Private HTTPS gateway for the recovery Pod. No ACME, real DNS, routing or production keys."""
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

import portal_encoding
from .runtime import CODER, IDP, CLOUD, HOSTS, launch, portal_archive, write


def nginx():
    """Use the approved site configuration with only its listener changed."""
    body = portal_encoding.server()['nginx.conf']
    if body.count('listen 8080;') != 1:
        raise ValueError('unexpected portal listener')
    return body.replace('listen 8080;', 'listen 127.0.0.1:8082;').encode()


CADDYFILE = '''{
    admin off
    auto_https off
    persist_config off
    log {
        output discard
    }
}
(local_only) {
    bind 127.0.0.1
    tls /tmp/cert.pem /tmp/key.pem
}
https://%s {
    import local_only
    reverse_proxy /lab/* 127.0.0.1:8082
    reverse_proxy /api/v2/lab/platform/* 127.0.0.1:8099
    handle /check-resources {
        rewrite * /healthz
        reverse_proxy 127.0.0.1:18710
    }
    reverse_proxy 127.0.0.1:3000
}
https://%s {
    import local_only
    reverse_proxy 127.0.0.1:8180
}
https://%s {
    import local_only
    reverse_proxy 127.0.0.1:8080
}
''' % (CODER, IDP, CLOUD)


def issue():
    """Private CA exists only in memory. Each run generates a new short-lived chain."""
    now = datetime.now(timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Temporary 02 recovery')])
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    leaf = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, CODER)])

    def cert(name, key):
        return (x509.CertificateBuilder().subject_name(name).issuer_name(ca_name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=2)).not_valid_after(now + timedelta(hours=1)))

    ca = (cert(ca_name, ca_key).add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .sign(ca_key, hashes.SHA256()))
    server = (cert(leaf, leaf_key).add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
              .add_extension(x509.SubjectAlternativeName([x509.DNSName(host) for host in HOSTS]), critical=False)
              .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
              .sign(ca_key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    return (ca.public_bytes(pem), server.public_bytes(pem),
            leaf_key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def gateway(ex, binary, *, portal_only=False):
    ca, cert, key = issue()
    routes = CADDYFILE
    if portal_only:
        # No Coder in a static delivery trial.
        routes = routes.replace('reverse_proxy 127.0.0.1:3000', 'reverse_proxy 127.0.0.1:8082')
    write(ex, 'gateway', 'caddy', binary, executable=True)
    write(ex, 'gateway', 'Caddyfile', routes.encode())
    write(ex, 'gateway', 'cert.pem', cert)
    write(ex, 'gateway', 'key.pem', key)
    launch(ex, 'gateway', XDG_CONFIG_HOME='/tmp/config', XDG_DATA_HOME='/tmp/data')
    write(ex, 'browser', 'ca.pem', ca)
    launch(ex, 'browser')
    return ca


def start(ex, offline):
    ex.execute('portal', 'tar', '-xf', '-', '-C', '/tmp', data=portal_archive(offline.files))
    write(ex, 'portal', 'nginx.conf', nginx())
    launch(ex, 'portal')
    ca = gateway(ex, offline.gateway)
    for role in ('coder', 'resources'):
        write(ex, role, 'ca.pem', ca)
    return ca
