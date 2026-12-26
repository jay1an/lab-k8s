"""Manage only the non-root service that drains the account-management queue.

Install, verification and retirement use the same pinned package and one
unique crontab entry. The worker's own lock protects manual operations too.
"""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import worker_package as package
from worker_package import CONTROL, ROOT, STATE, RELEASES, LAUNCH, WORKER, private, require

TAG = b'# lab-student-services-v1'
HEARTBEAT = STATE / 'queue.json'
LOCK = STATE / 'consumer.lock'
PYTHON = '/usr/bin/python3'
CRON = '/usr/bin/crontab'


def entry(revision, checksum):
    require(package.DIGEST.fullmatch(checksum), 'invalid package digest')
    script = package.mount(revision) / LAUNCH
    return f'* * * * * {PYTHON} -IBu {script} tick {checksum} '.encode() + TAG + b'\n'


def installed(data):
    tagged = [line for line in data.splitlines(keepends=True) if TAG in line]
    if not tagged:
        return None
    require(len(tagged) == 1, 'duplicate student consumer')
    pattern = re.escape(str(RELEASES).encode()) + rb'/([a-f0-9]{40})/[^ ]+ tick ([a-f0-9]{64}) '
    match = re.search(pattern, tagged[0])
    require(match, 'unexpected student schedule, stopped')
    pair = tuple(s.decode() for s in match.groups())
    require(tagged[0] == entry(*pair), 'changed student schedule, stopped')
    return pair


def update(original, desired):
    found = installed(original)
    require(not original or original.endswith(b'\n'), 'truncated crontab')
    if found == desired:
        return original
    value = entry(*desired) if desired else b''
    return original.replace(entry(*found), value) if found else original + value


def read_cron():
    result = subprocess.run(
        [CRON, '-l'], capture_output=True, env=dict(package.environment(), LC_ALL='C'), timeout=15
    )
    if result.returncode == 1 and result.stderr.startswith(b'no crontab for '):
        return b''
    require(not result.returncode and not result.stderr, 'cannot verify user service list')
    return result.stdout


def write_cron(before, after):
    require(before == read_cron(), 'service list changed, retry')
    if before != after:
        subprocess.run([CRON, '-'], input=after, capture_output=True, check=True, timeout=15)
    require(read_cron() == after, 'service list readback failed')


def write_status(revision, phase, **details):
    payload = dict(version=revision, phase=phase, timestamp=int(time.time()), **details)
    with tempfile.NamedTemporaryFile(mode='w', dir=STATE, delete=False) as file:
        json.dump(payload, file)
        file.flush()
        os.fsync(file.fileno())
    os.replace(file.name, HEARTBEAT)


def status(revision):
    private(HEARTBEAT)
    payload = json.loads(HEARTBEAT.read_text())
    require(payload['version'] == revision, 'consumer is running a different release')
    phase = payload['phase']
    require(phase in ('running', 'complete', 'deferred'), 'student queue failed')
    age = time.time() - payload['timestamp']
    require(-5 < age < (1800 if phase == 'running' else 190), 'student queue heartbeat expired')
    return phase


def execute(revision, action):
    release = package.mount(revision)
    require(action in ('--check', '--once'), 'unknown queue action')
    result = subprocess.run(
        [PYTHON, '-IBu', release / WORKER, action],
        cwd=release,
        env=package.environment(),
        capture_output=True,
        text=True,
    )
    # The queue can include arbitrary names and credentials. Retain only
    # counts, fixed outcome codes and source locations for troubleshooting.
    locations = [
        line
        for line in result.stderr.splitlines()
        if re.fullmatch(r'Student services [A-Za-z_]+(?: [A-Za-z_0-9.]+@[0-9]+){1,6}', line)
    ]
    counts = dict(
        claims=sum(line.startswith('Claim ') for line in result.stdout.splitlines()),
        deferred=sum(line.startswith('Deferred ') for line in result.stdout.splitlines()),
    )
    if action == '--check':
        if result.returncode and locations:
            print(locations[-1], file=sys.stderr)
        require(
            result.returncode == 0 and 'PASS read-only directory' in result.stdout,
            'student worker readiness failed',
        )
    return result.returncode, counts, locations[-3:]


def tick(checksum):
    revision = ROOT.name
    require(package.mount(revision) == ROOT, 'tick only from a frozen release')
    require(installed(read_cron()) == (revision, checksum), 'release no longer installed')
    write_status(revision, 'running')
    try:
        package.validate(ROOT, checksum)
        rc, counts, frames = execute(revision, '--once')
        if rc and (rc != 1 or not counts['deferred']):
            raise RuntimeError('worker did not complete')
        write_status(revision, 'deferred' if rc else 'complete', **counts, locations=frames)
    except BaseException:
        write_status(revision, 'failed')
        raise


def approved_package(action, current, k):
    """Never derive a rollback package from the contents of the releases directory."""
    from r71 import versions

    original = versions.R87_OPERATOR, versions.R87_INVENTORY
    previous = versions.R97_OPERATOR, versions.R97_INVENTORY
    wanted = versions.STUDENT_OPERATOR, versions.STUDENT_INVENTORY
    if action == 'restore':
        from controller_release import deployed
        from r71.service_compatibility import check_move

        require(current in (wanted, previous), 'unknown current consumer')
        require(deployed() == versions.R88_CONTROLLER, 'restore the matching Runtime before this worker')
        check_move(k, versions.STATES['r97'], versions.STATES['r97'])
        return previous
    if action in ('prepare', 'install'):
        require(
            not current or current in (original, previous) or current[0] == wanted[0],
            'check current student consumer before upgrade',
        )
        digest = package.prepare(wanted[0])
        require(
            not current or current[0] != wanted[0] or current[1] == digest,
            'same revision with different inventory',
        )
        require(digest == wanted[1], 'package inventory differs from the approved build')
        return wanted
    require(
        action == 'verify' and current and current[0] == wanted[0], 'install approved queue release first'
    )
    require(current[1] == wanted[1], 'unexpected installed inventory')
    return current


def check_receipt(revision, digest):
    import controller_contract

    controller_contract.verify(package.mount(revision), STATE, digest)


def runtime_transition(digest, action):
    from controller_release import reconcile
    from r71.versions import STUDENT_OPERATOR, STUDENT_INVENTORY

    pair = installed(read_cron())
    require(pair == (STUDENT_OPERATOR, STUDENT_INVENTORY), 'check the installed student worker')
    reconcile(pair, digest, action)


def release_action(action):
    require(ROOT == CONTROL, 'manage releases from control-01')
    from student_control import context

    context()
    from student_access import require_acceptance
    from release_bundle import k

    original = read_cron()
    current = installed(original)
    if action == 'disable':
        write_cron(original, update(original, None))
        print('PASS disabled only student services consumer')
        return
    require_acceptance(k, STATE)
    expected = approved_package(action, current, k)
    revision, digest = expected
    # An older package has its own asset layout. Verify the inventory
    # before asking the frozen release to validate its dependencies.
    package.validate_inventory(package.mount(revision), digest)
    if action != 'restore':
        from controller_release import deployed, reconcile

        runtime = deployed()
        reconcile(expected, runtime.digest, 'verify' if action == 'verify' else 'stage')
    execute(revision, '--check')
    if action in ('install', 'restore'):
        require(
            subprocess.call(['/usr/bin/systemctl', 'is-active', '--quiet', 'cron']) == 0, 'cron unavailable'
        )
        write_cron(original, update(original, expected))
    elif action == 'verify':
        require(deployed() == runtime, 'Runtime changed during verification')
        require(installed(read_cron()) == expected, 'consumer changed')
        print('PASS consumer heartbeat', status(revision))
    print('PASS student consumer', action, revision[:12])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'install', 'verify', 'restore', 'disable', 'tick'])
    parser.add_argument('checksum', nargs='?')
    args = parser.parse_args()
    require(bool(args.checksum) == (args.action == 'tick'), 'invalid argument')
    os.umask(0o077)
    package.operator_site.load(ROOT)
    require(STATE.resolve() == STATE, 'unexpected queue state')
    private(STATE)
    dispatch(args.action, args.checksum)


def dispatch(action, checksum=None):
    if action == 'tick':
        # Never wait inside cron. The frozen worker takes a shared backend
        # lock only around the actual delivery operation.
        with LOCK.open('a') as handle:
            private(LOCK)
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
            tick(checksum)
        return
    if action == 'verify':
        # Portal already owns backend.lock when it calls this read-only CLI.
        # Observe the same installed schedule and Runtime on both sides of
        # the probe instead of blocking either the release or a heartbeat.
        if LOCK.exists() or LOCK.is_symlink():
            private(LOCK)
        release_action('verify')
        return

    from maintenance_lock import maintenance

    with maintenance(LOCK, CONTROL / 'target/r71/backend.lock'):
        private(LOCK)
        release_action(action)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        import traceback

        where = traceback.extract_tb(exc.__traceback__)[-1]
        print('Student queue', type(exc).__name__, Path(where.filename).name, where.lineno, file=sys.stderr)
        sys.exit(1)
