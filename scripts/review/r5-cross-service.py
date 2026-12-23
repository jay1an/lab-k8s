#!/usr/bin/env python3
"""Local portal rehearsal with the real Policy, Resources, PostgreSQL and LiveApi.

Coder and Kubernetes are local HTTP fixtures. A new private database is always
used. This retains the R5 command name for existing runbooks and contributors.
"""
import argparse
import os
from pathlib import Path
import socket
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local import contracts, preview
from local.isolated import ROOT
from local.services import running


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--portal-tests', action='store_true', help='Run the HTTP client integration tests')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--serve', action='store_true', help='Keep a loopback-only portal preview running')
    mode.add_argument('--browser', action='store_true', help='Open the local student and admin views in Chromium')
    parser.add_argument('--port', type=int, default=4186, help='Local preview port')
    parser.add_argument('--isolated', action='store_true', help='Compatibility flag. Isolation is now the default.')
    args = parser.parse_args()
    port = None
    if args.serve or args.browser:
        if not 1024 <= args.port <= 65535:
            parser.error('expected an unprivileged port')
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', args.port if args.serve else 0))
            port = probe.getsockname()[1]
    os.umask(0o077)
    (ROOT / 'target').mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix='lab-cross-', dir=ROOT / 'target'))
    print('Results', output.relative_to(ROOT), flush=True)
    preview.handle_sigterm()
    try:
        with running(output, port) as stack:
            contracts.exercise(stack, args.portal_tests)
            if port:
                preview.serve(stack, port, browser=args.browser)
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
