"""One reversible change. Publish the callback last, withdraw it first."""

from keycloak_admin import admin_api
from release_bundle import require
from . import BACKCHANNEL, application, client, network


def update(api_factory, path, original, enabled):
    api = api_factory()
    target = client.desired(original, enabled)
    live = client.snapshot(api, path)
    if live == target:
        return
    # This also covers a lost response on an earlier PUT. Never reverse a
    # concurrent edit to a callback, mapper or other identity setting.
    require(live == client.desired(original, not enabled), 'Cloud login settings changed independently')
    client.transition(api, path, live, enabled=enabled)


def remove(parts):
    for part in reversed(parts):
        part.remove()
        require(not part.current(), 'still installed ' + part.name)


def change(action, verify_login, api_factory=admin_api):
    servers = network.check_servers()
    parts = [application.Setting(), *network.rules()]
    path, original = client.read(api_factory())
    enabled = BACKCHANNEL in original['attributes']
    present, missing = [], []
    for part in parts:
        (present if part.current() else missing).append(part)
    print('Cloud notification enabled', enabled, 'components', len(present), 'of', len(parts))

    if action == 'rollback':
        if enabled:
            update(api_factory, path, original, False)
        remove(present)
        application.verify(False)
        print('PASS notification disabled, only managed settings removed')
        return

    require(not enabled or not missing, 'incomplete active route, review or roll back before continuing')
    for rule in parts[1:]:
        if rule in missing:
            rule.install(dry=True)
    application.verify(parts[0] in present)
    if action == 'check':
        print('PASS ready servers, network policy validation, Cloud settings and OIDC client. No changes.')
        return
    require(action == 'apply' or (action == 'verify' and enabled), 'notification is not active')
    installed = []
    try:
        for part in missing:
            part.install()
            installed.append(part)
            require(part.current(), 'installation did not persist for ' + part.name)
        if missing:
            application.verify(True)
        require(servers == network.check_servers(), 'target moved before client update')
        if not enabled:
            update(api_factory, path, original, True)
        verify_login()
        require(
            servers == network.check_servers() and all(p.current() for p in parts),
            'servers or route changed during verification',
        )
        require(
            client.read(api_factory()) == (path, client.desired(original, True)),
            'unexpected change to login settings',
        )
    except BaseException:
        if not enabled:
            # Re-read with fresh credentials before removing any route. An
            # ambiguous update must leave a working receiver for investigation.
            update(api_factory, path, original, False)
            remove(installed)
            print('Restored previous session settings')
        raise
    print('PASS matching Cloud session ends, other device remains signed in')
