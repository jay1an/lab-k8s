"""Install one gated Nextcloud setting without rewriting the database or config.php."""

import base64
import json
from pathlib import Path

from member_contract import ISSUER
from release_bundle import k, require
from . import HOST, PATH

HERE = Path(__file__).resolve().parent
FILE = HERE.parents[2] / 'deploy/platform/nextcloud/identity/lab-cloud-session.config.php'


def program(name):
    source = (HERE / name).read_text()
    require(source.startswith('<?php\n'), 'missing CLI source')
    return source.removeprefix('<?php\n')


def setting_args(mode, directory='/var/www/html', uid=99):
    return (
        '-r',
        program('setting.php'),
        '--',
        mode,
        base64.b64encode(FILE.read_bytes()).decode(),
        directory,
        str(uid),
    )


def php(*args):
    return k(
        '--request-timeout=18s',
        '-n',
        'lab-cloud',
        'exec',
        'cloud-0',
        '-c',
        'app',
        '--',
        'php',
        '-d',
        'display_errors=0',
        *args,
    )


class Setting:
    name = 'Nextcloud host and route'

    def current(self):
        state = php(*setting_args('inspect'))
        require(state in ('installed', 'absent'), 'unexpected Nextcloud session setting')
        return state == 'installed'

    def install(self):
        require(php(*setting_args('install')) == 'installed', 'Nextcloud setting installation failed')

    def remove(self):
        require(php(*setting_args('remove')) == 'absent', 'Nextcloud setting removal failed')


def verify(installed):
    for method, path in (('GET', PATH), ('POST', '/login'), ('POST', PATH)):
        allow = installed and method == 'POST' and path == PATH
        expected = {'local': allow, 'private': allow, 'direct': allow, 'public': True}
        if allow:
            expected.update(status=200, issuer=True)
        response = php('-r', program('discovery.php'), '--', HOST, method, path, ISSUER if allow else '')
        require(json.loads(response) == expected, 'Nextcloud route or discovery mismatch')
