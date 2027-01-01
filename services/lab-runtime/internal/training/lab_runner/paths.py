"""Open only allowed paths relative to trusted directory descriptors."""

import contextlib
import os
import re
import stat

D_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
F_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
NEW_FILE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
EXCLUDED = {'__pycache__', 'node_modules', 'venv', 'env', 'LabRuns'}
PRIVATE = re.compile(
    r'(^id_(rsa|ed25519|ecdsa|dsa)$|[.](pem|p12|pfx|key|kubeconfig)$|^(credentials|secrets?|kubeconfig)([.].*)?$)',
    re.I,
)


class Reject(Exception):
    pass


def parts(relative):
    names = relative.split('/')
    if len(names) > 12 or any(
        not s
        or s[0] in '.-~'
        or os.fsencode(s).decode() != s
        or '\\' in s
        or ':' in s
        or not s.isprintable()
        for s in names
    ):
        raise Reject('bad_path')
    return names


@contextlib.contextmanager
def folder(root, path, create=False):
    fd = os.dup(root)
    try:
        for child in parts(path):
            if create:
                os.mkdir(child, 0o700, dir_fd=fd)
            other = os.open(child, D_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = other
        yield fd
    finally:
        os.close(fd)


def regular_info(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Reject('unsafe_file')
    return info


def regular(fd):
    return regular_info(os.fstat(fd))


def child_file(root, relative):
    names = parts(relative)
    if len(names) == 1:
        fd = os.open(names[0], F_FLAGS, dir_fd=root)
    else:
        with folder(root, '/'.join(names[:-1])) as parent:
            fd = os.open(names[-1], F_FLAGS, dir_fd=parent)
    return os.fdopen(fd, 'rb')
