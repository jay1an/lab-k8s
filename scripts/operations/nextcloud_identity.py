"""Versioned input files for the initial Nextcloud OIDC enrollment."""

import json
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2] / 'deploy/coder-candidate/r45'


def fixture(name):
    return json.loads((CONFIG / ('keycloak-nextcloud-' + name + '.json')).read_text())
