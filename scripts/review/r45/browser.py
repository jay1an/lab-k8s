"""Run the R45 browser probe against a committed portal with isolated npm tools."""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import subprocess
import sys

here = Path(__file__).resolve().parent
repo = here.parents[2]
env = dict(os.environ, PATH=str(repo.parent / 'tools/bin') + ':' + os.environ['PATH'])
ref = subprocess.check_output(['git', 'rev-parse', '--verify', sys.argv[1] + '^{commit}'], text=True).strip()
print('source', ref, flush=True)
with TemporaryDirectory(dir=repo / 'target', prefix='r45-ui-') as folder:
    stage = Path(folder)
    env['TMPDIR'] = folder
    with subprocess.Popen(['git', 'archive', ref, 'web/lab-portal', 'contracts'], stdout=subprocess.PIPE) as src:
        subprocess.run(['tar', '-x', '-C', stage], stdin=src.stdout, check=True)
        if src.wait():
            sys.exit('git archive failed')
    portal = Path('web/lab-portal')
    lock = portal / 'package-lock.json'
    if (repo / lock).read_bytes() != (stage / lock).read_bytes():
        sys.exit('portal dependencies differ')
    (stage / portal / 'node_modules').symlink_to(repo / portal / 'node_modules')
    subprocess.run(['npm', 'install', '--offline', '--ignore-scripts', '--no-audit', '--no-fund',
                    '@sparticuz/chromium@133.0.0', 'playwright-core@1.50.1'], cwd=stage, env=env, check=True)
    sys.exit(subprocess.run(['node', here / 'browser.cjs'], cwd=stage, env=env).returncode)
