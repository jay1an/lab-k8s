"""Copy and verify a project while keeping input mounts and generated files separate."""

import contextlib
import hashlib
import os
import stat

from .paths import (
    D_FLAGS,
    EXCLUDED,
    F_FLAGS,
    NEW_FILE,
    PRIVATE,
    Reject,
    folder,
    parts,
    regular,
    regular_info,
)

MAX_FILES = 50_000


def input_slot(spec):
    """Only a strict descendant may replace a directory in the project copy."""
    if spec.get('project_source', '') != spec.get('input_source', ''):
        return None
    source = spec.get('input', '')
    prefix = spec['project'] + '/'
    if not source.startswith(prefix):
        return None
    relative = source[len(prefix) :]
    parts(relative)
    if spec['script'] == relative or spec['script'].startswith(relative + '/'):
        raise Reject('bad_path')
    return 'project/' + relative


def check_mount(fd):
    # Never run against an empty placeholder or writable copy. The Job
    # must expose the same directory read-only at both mount points.
    original = os.open('/input', D_FLAGS)
    try:
        if not os.path.samestat(os.fstat(original), os.fstat(fd)) or not all(
            os.fstatvfs(n).f_flag & os.ST_RDONLY for n in (original, fd)
        ):
            raise Reject('project_changed')
    finally:
        os.close(original)


# A bounded, private file list distinguishes original inputs from generated
# outputs. If exceptionally long names exceed the budget, the legacy fallback
# still requires the exact same project digest.
INDEX_NAME = '.lab-project'
INDEX_LIMIT = 8 << 20


class Tree:
    def __init__(self, slot=None, *, preflight_script=None, include=None, check_contents=False):
        self.include = include
        self.index = bytearray()
        self.check_contents = check_contents
        self.files = 0
        self.bytes = 0
        self.digest = hashlib.sha256()
        self.slot = slot
        self.found_input = False
        self.preflight = preflight_script is not None
        self.entry = 'project/' + preflight_script if self.preflight else None
        self.found_entry = False

    def record(self, path):
        if self.index is None:
            return
        encoded = path.encode()
        if len(self.index) + bool(self.index) + len(encoded) > INDEX_LIMIT:
            self.index = None
            return
        if self.index:
            self.index.append(0)
        self.index.extend(encoded)

    def project(self, src, dst=None, *, single=None):
        if single is None:
            self.walk(src, dst, 'project')
        else:
            # Never enumerate the parent of a standalone entry, even for sizing.
            info = regular_info(os.stat(single, dir_fd=src, follow_symlinks=False))
            self.found_entry = True
            if self.preflight and not self.check_contents:
                self.count(info, False)
            else:
                if dst is not None or (self.check_contents and self.include is None):
                    self.record('project/' + single)
                self.copy_one(src, dst, single, 'project/' + single, False)
        if self.slot and not self.found_input:
            raise Reject('bad_path')
        if self.preflight and not self.found_entry:
            raise Reject('script_missing')

    def count(self, info, dependencies):
        self.bytes += info.st_size
        if self.bytes > (1024 if dependencies else 512) * (1 << 20):
            raise Reject('project_too_large')

    def walk(self, src, dst, prefix, dependencies=False, depth=0):
        if depth > 30:
            raise Reject('project_too_large')
        entries = []
        with os.scandir(src) as stream:
            for entry in stream:
                name = entry.name
                # Resume from the original run without copying generated files,
                # checkpoints, logs or library data into the new code snapshot.
                if (
                    self.include is not None
                    and not dependencies
                    and prefix + '/' + name not in self.include
                ):
                    continue
                if (
                    (self.preflight or dst is not None)
                    and not dependencies
                    and (name.startswith('.') or name in EXCLUDED)
                ):
                    continue
                if (
                    not name.isprintable()
                    or '/' in name
                    or '\\' in name
                    or (not dependencies and PRIVATE.search(name))
                ):
                    raise Reject('unsafe_file')
                self.files += 1
                if self.files > MAX_FILES:
                    raise Reject('project_too_large')
                entries.append(name)
        for name in sorted(entries):
            path = prefix + '/' + name
            # Rebuild the exclusion index only for older runs that have none.
            # This preview is trusted only after the project digest matches.
            if self.check_contents and self.include is None and not dependencies:
                self.record(path)
            info = os.stat(name, dir_fd=src, follow_symlinks=False)
            mode = info.st_mode
            if stat.S_ISDIR(mode):
                with contextlib.ExitStack() as stack:
                    fd = os.open(name, D_FLAGS, dir_fd=src)
                    stack.callback(os.close, fd)
                    if path == self.slot:
                        # Keep just the mount point. Never enumerate or hash
                        # the input, even when validating the mounted copy.
                        if dst is not None:
                            os.mkdir(name, 0o700, dir_fd=dst)
                            self.record(path)
                        elif not self.preflight:
                            check_mount(fd)
                        self.digest.update(b'I\x00' + path.encode() + b'\x00')
                        self.found_input = True
                        continue
                    if (self.preflight or dst is not None) and not dependencies:
                        try:
                            os.stat('pyvenv.cfg', dir_fd=fd, follow_symlinks=False)
                            continue
                        except FileNotFoundError:
                            pass
                    out = None
                    if dst is not None:
                        os.mkdir(name, 0o700, dir_fd=dst)
                        if not dependencies:
                            self.record(path)
                        out = os.open(name, D_FLAGS, dir_fd=dst)
                        stack.callback(os.close, out)
                    self.digest.update(b'D\x00' + path.encode() + b'\x00')
                    self.walk(fd, out, path, dependencies, depth + 1)
            elif stat.S_ISREG(mode):
                if path == self.entry:
                    self.found_entry = True
                if self.preflight and not self.check_contents:
                    self.count(regular_info(info), dependencies)
                else:
                    if dst is not None and not dependencies:
                        self.record(path)
                    self.copy_one(src, dst, name, path, dependencies)
            else:
                raise Reject('unsafe_file')

    def copy_one(self, src, dst, name, path, dependencies):
        with contextlib.ExitStack() as stack:
            file = stack.enter_context(os.fdopen(os.open(name, F_FLAGS, dir_fd=src), 'rb'))
            info = regular(file.fileno())
            self.count(info, dependencies)
            self.digest.update(b'F\x00' + path.encode() + b'\x00' + str(info.st_size).encode() + b'\x00')
            if dst is not None:
                out = stack.enter_context(
                    os.fdopen(
                        os.open(name, NEW_FILE, 0o700 if info.st_mode & 0o100 else 0o600, dir_fd=dst), 'wb'
                    )
                )
            left = info.st_size
            while left:
                block = file.read(min(1 << 20, left))
                if not block:
                    raise Reject('project_changed')
                if dst is not None:
                    out.write(block)
                self.digest.update(block)
                left -= len(block)
            if file.read(1) or os.fstat(file.fileno()).st_mtime_ns != info.st_mtime_ns:
                raise Reject('project_changed')


# This small index is only a filter. The server-held project digest must
# still match, even if a workspace writer edits the filter or replaces code.
def write_index(run, data):
    if data is not None:
        with os.fdopen(os.open(INDEX_NAME, NEW_FILE, 0o600, dir_fd=run), 'wb') as out:
            out.write(data)


def read_index(run):
    try:
        with os.fdopen(os.open(INDEX_NAME, F_FLAGS, dir_fd=run), 'rb') as f:
            regular(f.fileno())
            data = f.read(INDEX_LIMIT + 1)
    except FileNotFoundError:
        return None  # Earlier runs must reproduce the contract from source.
    return decode_index(data)


def decode_index(data):
    if not data or len(data) > INDEX_LIMIT or data.count(b'\x00') >= MAX_FILES:
        raise Reject('resume_project_changed')
    try:
        return set(data.decode().split('\x00'))
    except UnicodeDecodeError:
        raise Reject('resume_project_changed') from None


def verify(spec, contract, root='/run/lab'):
    run = os.open(root, D_FLAGS)
    try:
        tree = Tree(input_slot(spec))
        with folder(run, 'project') as src:
            tree.project(src)
        if spec.get('requirements'):
            with folder(run, 'packages') as src:
                tree.walk(src, None, 'packages', True)
        if contract != tree.digest.hexdigest():
            raise Reject('project_changed')
    finally:
        os.close(run)
