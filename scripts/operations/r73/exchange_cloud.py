"""Deploy the Nextcloud exchange adapter only. No workspaces or data files change."""
import argparse
import base64
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'r59'))
import cloud
from cloud import require

APP = 'lab_exchange_dav'
PREFIX = 'deploy/coder-candidate/r50/cloud/nextcloud/apps/' + APP
CHANGE = 'lib/Storage/ExchangeDAV.php'
BEFORE = 'd82c4a5eb043c3b6a5529cdee3bf901353b89a9a'
AFTER = '222dc4f2c5e7348ee4b3ff58e30d6a6d88cb50f2'


def plan():
    before = cloud.tree(BEFORE, PREFIX)
    after = cloud.tree(AFTER, PREFIX)
    require(before.keys() == after.keys(), 'exchange app file set changed')
    require({p for p in after if before[p] != after[p]} == {CHANGE}, 'unexpected app changes')
    files = {CHANGE: base64.b64encode(after[CHANGE]).decode('ascii')}
    return json.dumps({APP: [cloud.digests(before), cloud.digests(after), files]}).encode()


def check_adapter(staged):
    # Load the real parent class, without instantiating any account or using its storage.
    path = ('custom_apps/' + ('.r59-' + AFTER[:12] + '/' if staged else '') + APP + '/' + CHANGE)
    code = r"""
        require "lib/base.php";
        require_once $argv[1];
        $class = new ReflectionClass(\OCA\LabExchangeDav\Storage\ExchangeDAV::class);
        if (realpath($class->getFileName()) !== realpath($argv[1])) exit(2);
        $adapter = $class->newInstanceWithoutConstructor();
        if ($adapter->touch('example.py', 1700000000) !== false || $adapter->touch('example.py') !== false) exit(3);
        echo "PASS optional mtime declined without storage I/O\n";
    """
    subprocess.run(cloud.app + ['php', '-r', code, path], check=True, timeout=30)


def run(mode):
    pod = cloud.current()
    payload = plan()

    def apply(phase):
        require(cloud.current() == pod, 'Cloud instance changed')
        # PHP only. No theme cache change required.
        subprocess.run(cloud.app + ['python3', '-IB', '-c', cloud.operation, phase, AFTER[:12]],
                       input=payload, check=True, timeout=50)

    if mode == 'switch':
        apply('stage')
        check_adapter(True)
    apply(mode)
    if mode == 'stage':
        check_adapter(True)
    if mode in ('switch', 'verify'):
        apply('verify')
        check_adapter(False)
    require(cloud.current() == pod, 'Cloud instance changed')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=('inspect', 'stage', 'switch', 'verify'))
    mode = parser.parse_args().mode
    directory = cloud.root / 'target/r71'
    directory.mkdir(exist_ok=True, parents=True)
    with (directory / 'cloud.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run(mode)
