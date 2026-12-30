"""Private HTTPS gateway for the recovery Pod. No ACME, real DNS, routing or production keys."""
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from .runtime import CODER, IDP, CLOUD, HOSTS, launch, portal_archive, write

NGINX = b'''worker_processes 1;
pid /tmp/portal.pid;
error_log stderr crit;
events { worker_connections 64; }
http {
    access_log off;
    include /etc/nginx/mime.types;
    client_body_temp_path /tmp/client;
    proxy_temp_path /tmp/proxy;
    fastcgi_temp_path /tmp/fastcgi;
    scgi_temp_path /tmp/scgi;
    uwsgi_temp_path /tmp/uwsgi;
    server {
        listen 127.0.0.1:8082;
        root /tmp/www;
        location /lab/assets/ { try_files $uri =404; }
        location /lab/ { try_files $uri /lab/index.html; }
        location / { return 404; }
    }
}
'''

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


def start(ex, offline):
    ca, cert, key = issue()
    ex.execute('portal', 'sh', '-ec', 'mkdir /tmp/www; tar -xf - -C /tmp/www',
               data=portal_archive(offline.files))
    write(ex, 'portal', 'nginx.conf', NGINX)
    launch(ex, 'portal')
    write(ex, 'gateway', 'caddy', offline.gateway, executable=True)
    write(ex, 'gateway', 'Caddyfile', CADDYFILE.encode())
    write(ex, 'gateway', 'cert.pem', cert)
    write(ex, 'gateway', 'key.pem', key)
    launch(ex, 'gateway', XDG_CONFIG_HOME='/tmp/config', XDG_DATA_HOME='/tmp/data')
    for role in ('browser', 'coder', 'resources'):
        write(ex, role, 'ca.pem', ca)
    launch(ex, 'browser')
    return ca
