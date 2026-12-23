"""Observe the separate real QA trial from another portal tab.

Start after `accept.py --exchange prepare`, alongside `--exchange run`.
The training client remains responsible for measuring GPU usage and cleanup.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
TRIAL = ROOT / 'target/r71/trial.json'


def observe():
    for _ in range(180):
        record = json.loads(TRIAL.read_bytes())
        if record.get('deleted') or record.get('clean'):
            raise RuntimeError('the previous trial is already closed')
        if record.get('last'):
            break
        time.sleep(.5)
    else:
        raise RuntimeError('no QA submission observed')
    subprocess.run([sys.executable, '-IBu', ROOT / 'scripts/review/r59/portal.py',
                    '--user', 'qa', '--pages', 'completion', '--widths', '1360',
                    '--strict', '--label', 'r71-completion'], cwd=ROOT, timeout=130, check=True)


if __name__ == '__main__':
    os.umask(0o077)
    observe()
