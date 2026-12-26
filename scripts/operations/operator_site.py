"""Trusted location of an existing student operator. No credentials are stored here.

The checkout and a frozen release must resolve to the same private, local
configuration. Importing modules and running offline checks never reads it.
"""

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import socket
import stat
import subprocess
import tempfile

HOST = 'lab-control-01'
CONTEXT = 'kubernetes-admin@lab-gpu-cloud'
VERSION = 'v2.38.7+2a7bf82'
CODER_SHA = '5f21f1f135757dc2e9fce89cc210819fe04db395ad00dcbd60b7fcaf05891859'
QUEUE = Path('target/r79-operator')
PROFILE = Path('.config/lab-platform/operator.json')


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def control_root(root):
    """Derive the control directory without using cwd or an environment variable."""
    if root.parent.name == 'releases' and root.parent.parent.name == QUEUE.name:
        require(
            re.fullmatch('[0-9a-f]{40}', root.name) and root.parent.parent.parent.name == 'target',
            'unexpected package path',
        )
        return root.parents[3]
    return root


def protected(path, uid, *, directory=False, public=False):
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    require(
        path.resolve() == path
        and info.st_uid == uid
        and valid
        and not info.st_mode & (0o022 if public else 0o077),
        'review operator file ownership and permissions',
    )


def local_user():
    user = pwd.getpwuid(os.getuid())
    require(
        user.pw_uid != 0 and user.pw_uid == os.geteuid() and Path.home() == Path(user.pw_dir),
        'unexpected operator account',
    )
    return user


def identity():
    user = local_user()
    require(socket.gethostname() == HOST, 'unexpected operator host')
    current = subprocess.check_output(['/usr/bin/kubectl', 'config', 'current-context'], timeout=10)
    require(current.decode().strip() == CONTEXT, 'unexpected operator cluster')
    return user


@dataclass(frozen=True)
class Site:
    host: str
    context: str
    user: str
    control: Path
    credentials: Path
    binary: Path

    def validate(self, account, root=None):
        home = Path(account.pw_dir)
        require(
            (self.host, self.context, self.user) == (HOST, CONTEXT, account.pw_name),
            'operator identity changed',
        )
        require(root is None or control_root(root) == self.control, 'unexpected operator checkout')
        for path in (self.control, self.binary, self.credentials):
            require(
                path.is_absolute()
                and path.is_relative_to(home)
                and path != home
                and re.fullmatch(r'[/a-zA-Z0-9_.-]+', str(path)),
                'unexpected operator path',
            )
        protected(home, account.pw_uid, directory=True, public=True)
        protected(self.control, account.pw_uid, directory=True, public=True)
        protected(self.credentials, account.pw_uid, directory=True)
        for file in ('a1-inputs.json', 'coder-first-user.json'):
            protected(self.credentials / file, account.pw_uid)
        protected(self.binary, account.pw_uid, public=True)
        require(os.access(self.binary, os.X_OK), 'missing Coder executable')
        return self

    def check_binary(self):
        with self.binary.open('rb') as data:
            require(hashlib.file_digest(data, 'sha256').hexdigest() == CODER_SHA, 'unexpected Coder build')

    @property
    def owner_file(self):
        return self.credentials / 'coder-first-user.json'

    def dump(self):
        return json.dumps(asdict(self), default=str, sort_keys=True, indent=2) + '\n'


def read(account, root=None):
    src = Path(account.pw_dir) / PROFILE
    protected(src.parent, account.pw_uid, directory=True)
    protected(src, account.pw_uid)
    value = json.loads(src.read_text())
    for key in ('control', 'credentials', 'binary'):
        value[key] = Path(value[key])
    return Site(**value).validate(account, root)


def load(root=None):
    return read(identity(), root)


def enroll(account, target):
    """Bind an existing deployment. Never replace a profile or create credentials."""
    target.validate(account)
    target.check_binary()
    dest = Path(account.pw_dir) / PROFILE
    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    protected(dest.parent, account.pw_uid, directory=True)
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            staged = Path(tmp) / dest.name
            staged.write_text(target.dump())
            staged.chmod(0o600)
            os.link(staged, dest)
    require(read(account) == target, 'existing operator profile differs')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind', action='store_true', help='record the existing operator on this host')
    parser.add_argument('--credentials', type=Path, help='existing private Coder owner directory')
    parser.add_argument('--binary', type=Path, help='the approved Coder maintenance binary')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    os.umask(0o077)
    if args.bind:
        if not args.credentials or not args.binary:
            parser.error('--bind requires --credentials and --binary')
        user = identity()
        enroll(user, Site(HOST, CONTEXT, user.pw_name, root, args.credentials, args.binary))
    elif args.credentials or args.binary:
        parser.error('use --bind when supplying paths')
    load(root).check_binary()
    print('PASS operator identity, checkout, private directory and Coder binary')


if __name__ == '__main__':
    main()
