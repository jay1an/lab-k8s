"""Read-only checks of the lab Cloud app pages and the named folders only."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import exchange_pilot as auth
from verification_accounts import ACCOUNTS as accounts, ROOT as root, select

cloud = auth.cloud
base = cloud['nc']
mount = '我的实验文件'


def check(options):
    account = select(options.user, auth)

    def view(session, profile):
        uid = profile['id']
        auth.require(uid == cloud['pilot']['mapped'](1, account['idp_user_id']), 'Cloud identity')
        session.headers['requesttoken'] = session.get(base + '/csrftoken', timeout=15).json()['token']
        link = session.get(base + '/apps/portal_link/', timeout=15, allow_redirects=False)
        auth.require(
            link.status_code == 303
            and link.headers.get('location') == 'https://coder.lab.apple1ab.site/lab/',
            'return to portal',
        )
        if options.assets:
            batch = session.get(
                base + '/apps/lab_library/api/status',
                params={'ids': '0' * 32},
                headers={'X-Requested-With': 'XMLHttpRequest'},
                timeout=15,
                allow_redirects=False,
            )
            if options.user == 'teacher':
                auth.require(batch.status_code == 403, 'unauthorized progress request must be refused')
            else:
                auth.require(
                    batch.status_code == 200 and batch.json() == {'items': []},
                    'missing batch status handler',
                )
            print('PASS portal return and library progress scope')
        for name in (mount, 'datasets', 'models'):
            code, rights = cloud['props'](session, uid, name)
            print(options.user, name, code, rights)
            allowed = options.user in (('qa', 'a', 'b') if name == mount else ('qa', 'a', 'b', 'admin'))
            auth.require(code == (207 if allowed else 404), 'unexpected Cloud directory access')
            if allowed:
                auth.require(
                    rights and 'G' in rights and ('C' in rights) == (name == mount),
                    'unexpected directory permissions',
                )
        if options.inventory:
            return
        folder = root / 'target/r59' / options.label
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        cookies = [
            dict(
                name=c.name,
                value=c.value,
                url=base,
                secure=True,
                httpOnly=c.has_nonstandard_attr('HttpOnly'),
            )
            for c in session.cookies
            if c.domain.lstrip('.') == 'cloud.lab.apple1ab.site'
        ]
        args = dict(vars(options), cookies=cookies, base=base, mount=mount, folder=str(folder))
        subprocess.run(
            ['node', Path(__file__).with_suffix('.cjs')],
            input=json.dumps(args),
            text=True,
            cwd=root,
            check=True,
            timeout=120 + 30 * len(options.pages),
        )

    auth.require(
        cloud['pilot']['login'](account, 1, base + '/apps/user_oidc/code', view) is not None, 'OIDC'
    )


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('--user', choices=accounts, default='qa')
    parser.add_argument('--inventory', action='store_true')
    parser.add_argument('--label', default='cloud')
    parser.add_argument(
        '--pages',
        nargs='+',
        choices=[
            'exchange',
            'papers',
            'add',
            'detail',
            'datasets',
            'models',
            'files',
            'fromfiles',
            'people',
            'review',
            'students',
        ],
        default=['exchange'],
    )
    parser.add_argument('--widths', nargs='+', type=int, default=[1360, 390])
    parser.add_argument('--dark', action='store_true')
    parser.add_argument('--no-screens', action='store_true')
    parser.add_argument(
        '--preview', action='store_true', help='Replace only the paper app CSS/JS in the local browser'
    )
    parser.add_argument('--strict', action='store_true')
    parser.add_argument(
        '--assets',
        action='store_true',
        help='Check the actual network responses against the reviewed JS and CSS',
    )
    parser.add_argument(
        '--paper-revision', help='Compare live paper assets with a pinned commit during a phased release'
    )
    parser.add_argument('--scale', type=float, choices=[0.5, 0.6, 0.8, 1], default=1)
    args = parser.parse_args()
    auth.require(
        args.label.replace('-', '').isalnum() and all(310 <= w <= 2200 for w in args.widths), 'options'
    )
    auth.require(
        ('detail' not in args.pages or args.user in ('b', 'teacher', 'admin'))
        and ('people' not in args.pages or args.user == 'admin'),
        'choose an account with records',
    )
    auth.require(not (args.assets and args.preview), 'assets check requires a live server')
    if args.paper_revision is not None:
        auth.require(
            args.assets and re.fullmatch(r'[a-f0-9]{40}', args.paper_revision),
            'checking a paper revision requires --assets and a full Git commit',
        )
    check(args)
