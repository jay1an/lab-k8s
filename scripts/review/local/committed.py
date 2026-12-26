"""Run the committed verifier outside this checkout, without copying local build products."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

from .cloud_instance import PACKAGE, bundle, php_path
from .isolated import ROOT, environment, postgres_bin
from .scratch import temporary
from .prerequisites import account_tools


def tools(groups, options):
    """Pass only the local tool paths normally discovered relative to this checkout."""
    env = environment()
    if 'accounts' in groups:
        env.update(account_tools())
    if groups.intersection({'http', 'policy', 'student', 'accounts'}):
        postgres_env = env.copy()
        env['LAB_TEST_PG_BIN'] = str(postgres_bin(postgres_env))
        if 'LD_LIBRARY_PATH' in postgres_env:
            env['LAB_TEST_PG_LIB'] = postgres_env['LD_LIBRARY_PATH']
    if groups.intersection({'cloud', 'paper-roles'}):
        env['LAB_TEST_PHP'] = str(php_path())
    local_cloud = os.environ.get('LAB_TEST_NEXTCLOUD') or (ROOT / 'target/tools' / PACKAGE).is_file()
    browser = options.browser or bool(groups.intersection({'accounts', 'paper-roles'}))
    if 'paper-roles' in groups or options.nextcloud or (browser and local_cloud):
        env['LAB_TEST_NEXTCLOUD'] = str(bundle())
    if browser and os.environ.get('LAB_TEST_CJK_FONT'):
        env['LAB_TEST_CJK_FONT'] = str(Path(os.environ['LAB_TEST_CJK_FONT']).resolve(strict=True))
    return env


def extract_head(root):
    revision = subprocess.check_output(['git', 'rev-parse', '--verify', 'HEAD'], cwd=ROOT, text=True).strip()
    print('Checking committed tree', revision, flush=True)
    with subprocess.Popen(['git', 'archive', '--format=tar', revision], cwd=ROOT, stdout=subprocess.PIPE) as proc:
        with tarfile.open(fileobj=proc.stdout, mode='r|') as files:
            files.extractall(root, filter='data')
        if proc.wait():
            raise RuntimeError('git archive failed')


def retain_results(root, output):
    # Keep test evidence only. No browser profiles, packages or application data.
    for result in (root / 'target').glob('*'):
        if not result.name.startswith(('local-check-', 'lab-cross-')) or result.is_symlink() or not result.is_dir():
            continue
        for file in result.iterdir():
            evidence = file.suffix in ('.png', '.log') or file.name == 'paper-layout.json'
            if evidence and not file.is_symlink() and file.is_file():
                target = output / result.name
                target.mkdir(exist_ok=True)
                shutil.copyfile(file, target / file.name)


def run(options, selected):
    groups = set(selected)
    env = tools(groups, options)
    packages = []
    if groups.intersection({'portal', 'http'}):
        packages.append('web/lab-portal')
    if options.browser or groups.intersection({'accounts', 'paper-roles'}):
        packages.append('scripts/review/local/browser')
    with temporary('lab-committed-') as work:
        root = Path(work) / 'src'
        extract_head(root)
        for package in packages:
            subprocess.run(['npm', 'ci', '--offline', '--ignore-scripts', '--no-audit', '--no-fund'],
                           env=env, cwd=root / package, check=True, timeout=240)
        # Running the archived entrypoint in another process avoids importing
        # modules from the original working tree or the caller's current directory.
        command = [sys.executable, '-IBu', root / 'scripts/review/check.py', '--only', *selected]
        for option in ('browser', 'race', 'nextcloud'):
            if getattr(options, option):
                command.append('--' + option)
        results = ROOT / 'target'
        results.mkdir(exist_ok=True)
        output = Path(tempfile.mkdtemp(prefix='committed-', dir=results))
        try:
            subprocess.run(command, cwd=work, env=env, check=True)
        finally:
            retain_results(root, output)
            print('Retained logs and screenshots', output, flush=True)
