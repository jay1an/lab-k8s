"""Disposable NAS round trip. Simulated control-plane evidence and files, real scheduler."""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

platform = Path(__file__).resolve().parents[3] / 'deploy/platform'
sys.path.insert(0, str(platform))
from exchange_longhorn import contract, execution

base = platform / 'exchange_longhorn'


def fixture(name):
    return json.loads((base / 'tests' / (name + '.json')).read_text())


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def exercise(work, nas):
    row = fixture('fixtures')[0]
    volume = work / 'volume'
    files = volume / 'files'
    files.mkdir(parents=True)
    key = work / 'key'
    with key.open('xb') as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(os.urandom(32))
    paths = dict(BINDING=work/'binding', ANCHOR_FILE=work/'anchor', STATE_FILE=work/'state',
                 KEY_FILE=key, BACKUP_ROOT=nas, VOLUME_ROOT=volume, BACKUP_ENABLED='true')
    env = {'LAB_EXCHANGE_' + k: str(v) for k, v in paths.items()}
    snapshots = {}
    for i, phase in enumerate(('ready', 'retained')):
        binding = row['binding' if i == 0 else 'revoked_binding']
        anchor = fixture('anchor-' + phase + '.example')
        paths['BINDING'].write_text(json.dumps(binding))
        paths['ANCHOR_FILE'].write_text(json.dumps(anchor))
        obs = fixture('state-evidence.example')
        obs.update(generation=binding['generation'], phase='revoked' if i else 'ready',
                   retained=bool(i), observed_at=datetime.now(timezone.utc).isoformat())
        obs['source']['path'] = str(files)
        data = os.urandom(5242893 + i)
        (files / 'probe').write_bytes(data)
        for replaced in (True, False):
            state = json.dumps(obs)
            if replaced:
                state = state.replace('000000000065', '000000000099')
            paths['STATE_FILE'].write_text(state)
            result = subprocess.run([sys.executable, '-IB', base/'schedule/backup_entry.py'],
                                    env=env, stdout=subprocess.PIPE, timeout=60)
            report = json.loads(result.stdout)
            if replaced:
                check(result.returncode == 4 and report['status'] == 'skipped' and
                      'independent anchor' in report['reason'] and
                      len(list(nas.glob('*/*.bundle'))) == i, report)
                continue
            check(result.returncode == 0 and report['verified'] and report['files'] == 1 and
                  report['snapshot'] not in snapshots, report)
            snapshots[report['snapshot']] = data
        print('PASS scheduler', phase, 'replacement rejected, NAS snapshot created')
    for snap, expected in snapshots.items():
        target = work / snap
        args = binding, snap, nas, key, target, volume
        try:
            execution.restore_isolated(*args, anchor=anchor)
        except contract.ExchangeError as exc:
            check('explicit current authorization' in str(exc) and not target.exists(), exc)
        else:
            raise RuntimeError('unauthorized restore')
        report = execution.restore_isolated(*args, explicit=True, authorized=True, anchor=anchor)
        check(report['verified'] and (target/'probe').read_bytes() == expected, 'restore mismatch')
        print('PASS unauthorized restore denied, authorized restore matches', len(expected))


if __name__ == '__main__':
    check(subprocess.check_output(['findmnt', '-no', 'SOURCE', '/mnt/nas']).strip()
          == b'192.168.1.201:/nas', 'NAS target')
    with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp, tempfile.TemporaryDirectory(
            dir='/mnt/nas', prefix='r50-encrypted-') as nas:
        exercise(Path(tmp), Path(nas))
    print('PASS temporary files removed. Synthetic volume evidence only.')
