#!/usr/bin/env python3
"""Read-only host check for the armed, empty-admin-only migration."""
import argparse
import datetime
import json
import os
from pathlib import Path
import socket
import stat
import subprocess

OWNER = '913005cc-de2e-4ecc-a987-8dd770bcaf98'
SOURCE = Path('/data/lab-storage-platform/users/913005ccde2e4ecca9878dd770bcaf98/home')


def inspect_empty(path, expected_uid=10000, expected_gid=10000):
    if path.resolve(strict=True) != path.absolute():
        raise ValueError('source path contains a symlink')
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) != (expected_uid, expected_gid, 0o700):
            raise ValueError('source owner/mode changed; retain all data')
        with os.scandir(fd) as entries:
            if next(entries, None) is not None:
                raise ValueError('source is no longer empty; retain all data and stop')
        return {'empty': True, 'uid': info.st_uid, 'gid': info.st_gid, 'mode': '0700',
                'device': info.st_dev, 'inode': info.st_ino}
    finally:
        os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0 or socket.gethostname().split('.')[0] != 'lab-control-01':
        raise ValueError('run this read-only check in the control node sudo terminal')
    bundle = args.bundle.resolve(strict=True)
    armed = json.loads((bundle / 'ARMED.json').read_text())
    if armed['owner'] != OWNER or armed['state'] != 'COPYING' or armed['source'] != str(SOURCE):
        raise ValueError('unexpected migration scope')
    mount = json.loads(subprocess.check_output(['findmnt', '-J', '-M', '/data', '-o', 'TARGET,FSTYPE,UUID'],
                                              text=True, timeout=5))['filesystems'][0]
    if (mount['target'], mount['fstype'], mount['uuid']) != ('/data', 'ext4', armed['data_uuid']):
        raise ValueError('control data mount changed')
    result = {'owner': OWNER, 'source': str(SOURCE), 'nonce': armed['nonce'],
              'migration_created_at': armed['migration_created_at'],
              'checked_at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'source_metadata': inspect_empty(SOURCE), 'source_changed': False, 'files_deleted': False}
    receipt = bundle / 'checks/source-empty.json'
    # Exclusive creation rejects stale receipts/symlinks; the coordinator clears only its own old receipt before rearming.
    with os.fdopen(os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644), 'w') as output:
        json.dump(result, output, indent=2)
        output.write('\n')
    receipt.chmod(0o644)
    print(json.dumps({'source_empty': True, 'uid': 10000, 'gid': 10000,
                      'source_changed': False, 'files_deleted': False}))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        raise SystemExit('Empty-source check stopped: ' + str(error))
