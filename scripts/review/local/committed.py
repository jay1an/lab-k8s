"""Run the committed verifier outside this checkout, without copying local build products."""
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

from .isolated import ROOT, review_environment
from .scratch import temporary
from .toolchain import Plan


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
    plan = Plan.select(selected, options)
    with temporary('lab-committed-') as work:
        env = review_environment(work)
        env.update(plan.paths(env))
        root = Path(work) / 'src'
        extract_head(root)
        for package in plan.packages:
            subprocess.run(['npm', 'ci', '--offline', '--ignore-scripts', '--no-audit', '--no-fund'],
                           env=env, cwd=root / package, check=True, timeout=240)
        # Running the archived entrypoint in another process avoids importing
        # modules from the original working tree or the caller's current directory.
        command = [sys.executable, '-IBu', root / 'scripts/review/check.py', '--only', *selected]
        for option in ('browser', 'race', 'nextcloud', 'preflight'):
            if getattr(options, option):
                command.append('--' + option)
        output = None
        if not options.preflight:
            results = ROOT / 'target'
            results.mkdir(exist_ok=True)
            output = Path(tempfile.mkdtemp(prefix='committed-', dir=results))
        try:
            result = subprocess.run(command, cwd=work, env=env)
            if result.returncode:
                raise SystemExit(result.returncode)
        finally:
            if output:
                retain_results(root, output)
                print('Retained logs and screenshots', output, flush=True)
