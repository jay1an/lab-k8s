"""Read-only, real-account browser checks. Credentials stay in memory and are never passed on the command line."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'operations'))
import exchange_pilot as auth
from verification_accounts import PORTAL as accounts, ROOT as root, select


def browser(options):
    folder = root / 'target/r59' / options.label
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with auth.login(select(options.user, auth)) as session:
        cookies = [
            dict(
                name=c.name,
                value=c.value,
                url='https://coder.lab.apple1ab.site',
                secure=True,
                httpOnly=c.has_nonstandard_attr('HttpOnly'),
            )
            for c in session.cookies
            if c.domain.lstrip('.') in ('coder.lab.apple1ab.site', 'lab.apple1ab.site')
        ]
        args = dict(vars(options), cookies=cookies, folder=str(folder))
        if options.user == 'admin' and 'gpuusage' in (options.pages or []):
            args['verification_user'] = accounts['qa']
        subprocess.run(
            ['node', Path(__file__).with_suffix('.cjs')],
            input=json.dumps(args),
            text=True,
            cwd=root,
            check=True,
            timeout=90 + len(options.pages or range(18)) * 22,
        )


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('--preview', type=lambda x: str(Path(x).resolve(strict=True)))
    parser.add_argument('--user', choices=accounts, default='b')
    parser.add_argument('--widths', nargs='+', type=int, default=[1360, 390])
    parser.add_argument('--pages', nargs='+')
    parser.add_argument(
        '--example-revision', default='HEAD', help='Git revision for the student example download'
    )
    parser.add_argument('--label', default='live')
    parser.add_argument('--dark', action='store_true')
    parser.add_argument('--scale', type=float, choices=[0.6, 0.75, 1], default=1)
    parser.add_argument('--strict', action='store_true')
    parser.add_argument('--viewport', action='store_true')
    parser.add_argument('--no-screens', action='store_true')
    args = parser.parse_args()
    auth.require(
        args.label.replace('-', '').isalnum() and all(310 <= w <= 2200 for w in args.widths), 'options'
    )
    browser(args)
