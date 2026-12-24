"""Optional Cloud-first login against a disposable Nextcloud with the lab group mapping."""
import http.client
from pathlib import Path
import hashlib
import json
import os
import secrets
import shlex
import subprocess
import tarfile
from urllib.parse import urlsplit

from services import ROOT, REALM
from local.cloud_instance import test_cloud as cloud_fixture

CONFIG = ROOT / 'deploy/coder-candidate/r45'
PLUGIN = ROOT / 'target/review-r45.Q8MXYK2w/cache/user_oidc.tar.gz'
PLUGIN_SHA = '6f13fa0477144a6812d8648626c64cee91807d1d0b60ca41424543086b9e2775'


def configure(app, issuer, api):
    assert urlsplit(issuer).hostname == urlsplit(app.base).hostname == '127.0.0.1'
    client_secret = secrets.token_hex(24)
    callback = app.base + '/index.php/apps/user_oidc/code'
    groups = json.loads((CONFIG / 'keycloak-nextcloud-group-mapper.json').read_text())
    api('POST', REALM + '/clients', json.dumps(dict(clientId='nextcloud', secret=client_secret,
        enabled=True, publicClient=False, standardFlowEnabled=True, directAccessGrantsEnabled=False,
        redirectUris=[callback, callback.replace('/index.php/', '/')], protocolMappers=[groups])))
    with Path(os.environ.get('LAB_TEST_USER_OIDC', PLUGIN)).open('rb') as archive:
        if hashlib.file_digest(archive, 'sha256').hexdigest() != PLUGIN_SHA:
            raise ValueError('Expected the local user_oidc 8.13.0 package')
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode='r:gz') as files:
            files.extractall(app.web / 'apps', filter='data')
    # All endpoints in this instance live on loopback, including the issuer.
    (app.web / 'config/oidc.config.php').write_text("""<?php
$CONFIG = ['allow_local_remote_servers' => true, 'user_oidc' => [
    'auto_provision' => true, 'soft_auto_provision' => false,
    'enrich_login_id_token_with_userinfo' => true, 'use_pkce' => true,
]];
""")
    app.occ('app:enable', 'user_oidc')
    # The disposable PHP development server only listens on loopback, with
    # no TLS gateway. Never set this option on the real Cloud instance.
    app.occ('config:app:set', '--value=1', '--type=boolean', 'user_oidc', 'allow_insecure_http')
    options = []
    for line in (CONFIG / 'nextcloud-user-oidc.env').read_text().splitlines():
        if line.startswith('#   --'):
            options.extend(shlex.split(line[1:]))
    discovery, = [v for v in options if v.startswith('--discoveryuri=')]
    options.remove(discovery)
    options.append('--discoveryuri=' + issuer + '/realms/lab-candidate/.well-known/openid-configuration')
    assert '--clientsecret-env=NC_OIDC_CLIENT_SECRET' in options
    assert not any('https://' in value for value in options)
    result = subprocess.run([*app.php, 'occ', '--no-interaction', 'user_oidc:provider', 'nextcloud', *options],
                            cwd=app.web, env=dict(app.env, NC_OIDC_CLIENT_SECRET=client_secret),
                            capture_output=True, timeout=60)
    if result.returncode:
        raise RuntimeError('Cannot configure isolated Cloud provider')
    connection = http.client.HTTPConnection(app.address, timeout=10)
    try:
        connection.request('GET', '/index.php/apps/user_oidc/login/1')
        response = connection.getresponse()
        target = urlsplit(response.getheader('location', ''))
        if response.status not in (302, 303) or target.netloc != urlsplit(issuer).netloc:
            raise RuntimeError('Expected isolated Cloud login redirect, got HTTP ' + str(response.status))
    finally:
        connection.close()
