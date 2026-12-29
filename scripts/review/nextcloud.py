"""Test personal mounts and the paper flow on a disposable local Nextcloud."""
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
from local.browser_env import browser_environment
from local.paper_flow import verify
from local.project_views import RESOLVE, verify_views
from local.paper_graduation import verify_graduation
from local.paper_handoff import verify_handoff, verify_history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    with test_cloud(dav_resolve=RESOLVE) as app:
        result = subprocess.run([*app.php, HERE / 'r76/mounts.php'], cwd=app.web,
                                env=app.env, check=True, stdout=subprocess.PIPE, text=True, timeout=40)
        if result.stdout.strip() != 'verified':
            raise RuntimeError('personal mount check did not finish')
        print('PASS isolated Nextcloud personal views, peer isolation, revocation and mount replacement', flush=True)
        verify_views(app)
        verify(app, drill=True)
        if args.screenshots:
            args.screenshots.mkdir(parents=True, exist_ok=True)
            env = app.env.copy()
            # The Cloud fixture can be on a noexec tmpfs. Chromium needs an executable directory.
            env['TMPDIR'] = tempfile.gettempdir()
            fixture = {'base': app.base, 'password': app.passwords['student'], 'admin': app.passwords['admin']}
            with browser_environment(env, app.web) as browser_env:
                subprocess.run(['node', HERE / 'local/papers.cjs', args.screenshots.resolve()],
                               cwd=app.root, env=browser_env, timeout=180, check=True, input=json.dumps(fixture), text=True)
        verify_history(app)
        verify_graduation(app)
        verify_handoff(app)


if __name__ == '__main__':
    main()
