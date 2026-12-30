"""Start local copies using only the restored PG instance and per-run secrets."""
from contextlib import nullcontext
import json
import secrets

from . import edge, exercise, kube, postgres, runtime, tools
from .runtime import launch, write
from .visitor import Browser, PORTAL, ME


def password():
    return secrets.token_hex(32)


def local_logins(db):
    dsn = {}
    for database in postgres.DATABASES:
        service = database.split('_')[0]
        role = service + '_candidate_role'
        owner = db.sql(database, 'SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database()')
        kube.require(owner == role.encode(), 'restored database ownership changed')
        key = password()
        db.sql(database, f"ALTER ROLE {role} PASSWORD '{key}'")
        if service == 'keycloak':
            dsn[service] = (role, key)
        else:
            dsn[service] = f'postgres://{role}:{key}@127.0.0.1:5432/{database}?sslmode=disable'
    client = password()
    result = db.sql('keycloak_candidate_r8',
                    f"UPDATE client SET secret='{client}' WHERE client_id='coder' AND realm_id="
                    "(SELECT id FROM realm WHERE name='lab-candidate') RETURNING 1")
    kube.require(result == b'1', 'restored Coder client missing')
    return dsn, client


def platform(ex, server, offline):
    ca = edge.start(ex, offline)
    browser = Browser(ex)
    dsn, client = local_logins(server)
    launch(ex, 'keycloak', KC_DB_USERNAME=dsn['keycloak'][0], KC_DB_PASSWORD=dsn['keycloak'][1],
           JAVA_OPTS_APPEND='-Xms64m -Xmx512m -Djava.net.preferIPv4Stack=true')
    write(ex, 'resources', 'app', offline.resources, executable=True)
    write(ex, 'resources', 'token', password().encode())
    launch(ex, 'resources', KUBERNETES_API='https://127.0.0.1:19443', KUBERNETES_TOKEN_FILE='/tmp/token',
           KUBERNETES_CA_FILE='/tmp/ca.pem', LAB_RESOURCES_READ_TOKEN=password())
    write(ex, 'policy', 'app', offline.policy, executable=True)
    tools.install(ex)
    browser.check_portal(offline.files)
    browser.wait('resource reader health', PORTAL + '/check-resources')
    discovery = runtime.ISSUER + '/.well-known/openid-configuration'
    browser.wait('Keycloak discovery', discovery)
    kube.require(json.loads(browser.read(discovery))['issuer'] == runtime.ISSUER, 'issuer changed')
    launch(ex, 'coder', CODER_HTTP_ADDRESS='127.0.0.1:3000', CODER_PG_CONNECTION_URL=dsn['coder'],
           CODER_OIDC_CLIENT_SECRET=client, SSL_CERT_FILE='/tmp/ca.pem', CODER_TELEMETRY_ENABLE='false',
           CODER_DERP_SERVER_STUN_ADDRESSES='', CHECKPOINT_DISABLE='true', CODER_CACHE_DIRECTORY='/tmp/cache')
    browser.wait('Coder', PORTAL + '/api/v2/buildinfo')
    launch(ex, 'policy', LAB_POLICY_DATABASE_URL=dsn['policy'], LAB_POLICY_CODER_URL='http://127.0.0.1:3000',
           LAB_POLICY_CODER_TOKEN=password(), LAB_POLICY_ALLOWED_ORIGINS=PORTAL,
           LAB_POLICY_CSRF_KEY=password(), LAB_POLICY_PROVISIONER_TOKEN=password(),
           LAB_POLICY_RUNTIME_TOKEN=password(), LAB_POLICY_STORAGE_TOKEN=password())
    browser.wait('Policy anonymous denial', PORTAL + ME, 401)
    return browser, ca


def rehearsal(*, include_cloud, daily=False):
    from . import cloud, snapshot
    import exchange_pilot
    from verification_accounts import select

    kube.check_headroom(cloud=include_cloud)
    account = select('qa', exchange_pilot)
    offline = runtime.inputs()
    # Compare the deployed helper, but never run a second watcher against live Longhorn.
    helper = kube.get('lab-home-wake', 'configmap', 'lab-home-wake')
    kube.require(helper['data'] == {'wake.py': (kube.OPS / 'home-wake/wake.py').read_text()},
                 'Home watcher source mismatch')
    print('PASS Home watcher matches the offline copy, not started', flush=True)
    _, parts = postgres.snapshot()
    candidate = runtime.sites()
    media = nullcontext()
    if include_cloud:
        cloud.extend(candidate)
        media = snapshot.daily_copy() if daily else snapshot.temporary_copy()
    with media as source, exercise.start(candidate) as ex:
        runtime.verify_images(ex)
        server = postgres.RestoredPlatform(ex)
        server.restore(parts, cycle=False)
        browser, ca = platform(ex, server, offline)
        if source:
            cloud.restore(ex, source, ca)
        browser.login(account)
        if source:
            browser.check_cloud(exchange_pilot.nc['mapped'](1, account['idp_user_id']))
        server.stop()
