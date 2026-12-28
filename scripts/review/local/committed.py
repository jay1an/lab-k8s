"""Run a Git snapshot without copying working-tree products or operator settings."""

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

from .execution import run_step
from .isolated import ROOT, review_environment
from .scratch import temporary
from .toolchain import Plan

CHECK_FLAGS = ('browser', 'race', 'nextcloud')


def extract(root, revision):
    with subprocess.Popen(
        ['git', 'archive', '--format=tar', revision], cwd=ROOT, stdout=subprocess.PIPE
    ) as proc:
        with tarfile.open(fileobj=proc.stdout, mode='r|') as files:
            files.extractall(root, filter='data')
        if proc.wait():
            raise RuntimeError('git archive failed')


def retain_results(root, output):
    # Keep test evidence only. No browser profiles, packages or application data.
    screenshots = {}
    for result in (root / 'target').glob('*'):
        if (
            not result.name.startswith(('local-check-', 'lab-cross-'))
            or result.is_symlink()
            or not result.is_dir()
        ):
            continue
        for file in result.iterdir():
            evidence = file.suffix in ('.png', '.log') or file.name == 'paper-layout.json'
            if evidence and not file.is_symlink() and file.is_file():
                target = output / result.name
                target.mkdir(exist_ok=True)
                copy = target / file.name
                shutil.copyfile(file, copy)
                if file.suffix == '.png' and result.name.startswith('local-check-'):
                    screenshots[str(copy.relative_to(output))] = sha256(copy.read_bytes()).hexdigest()
    return screenshots


def save_summary(folder, report):
    # The last complete file remains readable if interrupted while writing.
    pending = folder / '.summary.tmp'
    pending.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    pending.replace(folder / 'summary.json')


@contextmanager
def evidence(revision, groups, flags, *, preflight):
    if preflight:
        yield None
        return

    results = ROOT / 'target'
    results.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix='committed-', dir=results))
    start = time.monotonic()
    report = {
        'version': 1,
        'revision': revision,
        'groups': list(groups),
        'flags': flags,
        'started_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'status': 'incomplete',
    }
    save_summary(output, report)
    print('Local verification record', output / 'summary.json', flush=True)
    try:
        yield output
    except BaseException as exc:
        # Do not persist exception text, process arguments, local paths or environment.
        report['status'] = 'interrupted' if isinstance(exc, KeyboardInterrupt) else 'failed'
        raise
    else:
        report['status'] = 'passed'
    finally:
        report['duration_seconds'] = round(time.monotonic() - start, 2)
        save_summary(output, report)
        print('Retained local results', output, flush=True)


def run(options, selected):
    plan = Plan.select(selected, options)
    revision = subprocess.check_output(
        ['git', 'rev-parse', '--verify', 'HEAD^{commit}'], cwd=ROOT, text=True
    ).strip()
    print('Checking committed tree', revision, flush=True)
    flags = ['--' + option for option in CHECK_FLAGS if getattr(options, option)]
    with (
        evidence(revision, selected, flags, preflight=options.preflight) as output,
        temporary('lab-committed-') as work,
    ):
        env = review_environment(work)
        env.update(plan.paths(env))
        root = Path(work) / 'src'
        extract(root, revision)
        for package in plan.packages:
            subprocess.run(
                ['npm', 'ci', '--offline', '--ignore-scripts', '--no-audit', '--no-fund'],
                env=env,
                cwd=root / package,
                check=True,
                timeout=240,
            )
        # Run the archived entrypoint in a second process. Use exactly the options recorded above.
        command = [sys.executable, '-IBu', root / 'scripts/review/check.py', '--parent-pid', str(os.getpid()),
                   '--only', *selected, *flags]
        if options.preflight:
            command.append('--preflight')
        screenshots = {}
        try:
            # The nested checker needs time to finish its own cancellation.
            exit_code = run_step(command, cwd=work, env=env, grace=75)
            if exit_code:
                raise SystemExit(exit_code)
        finally:
            if output:
                screenshots = retain_results(root, output)
        # Only a completed browser run can supply illustrations. A partial run
        # still keeps diagnostic files, without an index for redistribution.
        if output and screenshots:
            index = {'revision': revision, 'files': screenshots}
            (output / 'screenshots.json').write_text(json.dumps(index, sort_keys=True, indent=2) + '\n')
