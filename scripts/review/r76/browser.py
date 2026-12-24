"""Exercise only this trial's Cloud folders in a read-only Portal/Cloud browser."""
import argparse
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from r76 import roundtrip as rt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preview', help='full commit of an already built release')
    parser.add_argument('--mobile', action='store_true')
    args = parser.parse_args()
    preview = None
    if args.preview:
        rt.require(re.fullmatch('[0-9a-f]{40}', args.preview), 'expected preview commit')
        preview = str((rt.ROOT / 'target/portal-builds' / args.preview / 'dist').resolve(strict=True))
    data = rt.receipt()
    rt.require(data.get('checked') and not data.get('clean'), 'check the QA fixture first')
    rt.require(rt.web.svc.k('config', 'current-context') == rt.web.CONTEXT, 'wrong context')
    with rt.t.w.login(rt.t.w.a) as session:
        cookies = [dict(name=c.name, value=c.value, url=rt.t.auth.base, secure=True,
                        httpOnly=c.has_nonstandard_attr('HttpOnly')) for c in session.cookies
                   if c.domain.lstrip('.') in ('coder.lab.apple1ab.site', 'lab.apple1ab.site')]
        rt.require(cookies and rt.t.auth.base == 'https://coder.lab.apple1ab.site', 'portal login')
        rt.visit(lambda files: files.browser('r76/browser.cjs', portalCookies=cookies, host=rt.t.auth.base,
                                             fixture=data, preview=preview, mobile=args.mobile))


if __name__ == '__main__':
    os.umask(0o077)
    main()
