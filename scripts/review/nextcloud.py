"""Run the paper flow in a short-lived Nextcloud on loopback, with no external services."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from local.cloud_instance import test_cloud
from local.paper_flow import verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    with test_cloud() as app:
        verify(app)
        if args.screenshots:
            args.screenshots.mkdir(parents=True, exist_ok=True)
            env = app.env.copy()
            # The Cloud fixture can be on a noexec tmpfs. Chromium needs an executable directory.
            env['TMPDIR'] = tempfile.gettempdir()
            if os.environ.get('LAB_BROWSER_DEPS'):
                env['LAB_BROWSER_DEPS'] = str(Path(os.environ['LAB_BROWSER_DEPS']).resolve())
            fixture = {'base': app.base, 'password': app.passwords['student']}
            subprocess.run(['node', HERE / 'local/papers.cjs', args.screenshots.resolve()],
                           cwd=app.root, env=env, timeout=180, check=True, input=json.dumps(fixture), text=True)


if __name__ == '__main__':
    main()
