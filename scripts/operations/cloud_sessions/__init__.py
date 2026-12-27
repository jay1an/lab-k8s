"""Keycloak notifies Nextcloud when a browser session ends."""

from urllib.parse import urlsplit

PATH = '/index.php/apps/user_oidc/backchannel-logout/nextcloud'
HOST = 'cloud.lab-cloud.svc.cluster.local'
SERVICE = f'http://{HOST}:8080'
BACKCHANNEL = 'backchannel.logout.url'
REQUIRE_SID = 'backchannel.logout.session.required'
OFFLINE = 'backchannel.logout.revoke.offline.tokens'


def logout_attributes(service=SERVICE):
    """Use the same session policy with real connectors on isolated loopback."""
    local = urlsplit(service)
    if service != SERVICE and not (
        local.hostname == '127.0.0.1' and local.port and service == f'http://127.0.0.1:{local.port}'
    ):
        raise ValueError('unexpected Cloud service')
    return {BACKCHANNEL: service + PATH, REQUIRE_SID: 'true', OFFLINE: 'false'}
