"""Executed by the fixed image with python -I -B, never imported from Home.

Preparation is CPU-only and never imports project modules. The training Pod
only sees the dedicated copy, optional read-only inputs and private scratch.
"""
import base64
import contextlib
import errno
import fcntl
import hashlib
import importlib.metadata
import ipaddress
import json
import os
import re
import selectors
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid

D_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
F_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
NEW_FILE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
EXCLUDED = {'__pycache__', 'node_modules', 'venv', 'env', 'LabRuns'}
PRIVATE = re.compile(r'(^id_(rsa|ed25519|ecdsa|dsa)$|[.](pem|p12|pfx|key|kubeconfig)$|^(credentials|secrets?|kubeconfig)([.].*)?$)', re.I)
# Only index package names and version specifiers. Paths, flags, URLs,
# environment markers and custom indexes do not belong to a training plan.
PACKAGE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.!+,<>=~* -]{0,255}')
INDEX = 'https://lab-python-index.lab-python-index.svc.cluster.local:8443/simple/'
MAX_FILES = 50000


class Reject(Exception):
    pass


def parts(relative):
    names = relative.split('/')
    if len(names) > 12 or any(not s or s[0] in '.-~' or os.fsencode(s).decode() != s
                              or '\\' in s or ':' in s or not s.isprintable() for s in names):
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


def input_slot(spec):
    """Only a strict descendant may replace a directory in the project copy."""
    if spec.get('project_source', '') != spec.get('input_source', ''):
        return None
    source = spec.get('input', '')
    prefix = spec['project'] + '/'
    if not source.startswith(prefix):
        return None
    relative = source[len(prefix):]
    parts(relative)
    if spec['script'] == relative or spec['script'].startswith(relative + '/'):
        raise Reject('bad_path')
    return 'project/' + relative


def check_mount(fd):
    # Never run against an empty placeholder or writable copy. The Job
    # must expose the same directory read-only at both mount points.
    original = os.open('/input', D_FLAGS)
    try:
        if (not os.path.samestat(os.fstat(original), os.fstat(fd)) or
                not all(os.fstatvfs(n).f_flag & os.ST_RDONLY for n in (original, fd))):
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
                if self.include is not None and not dependencies and prefix + '/' + name not in self.include:
                    continue
                if (self.preflight or dst is not None) and not dependencies and (name.startswith('.') or name in EXCLUDED):
                    continue
                if not name.isprintable() or '/' in name or '\\' in name or (not dependencies and PRIVATE.search(name)):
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
                    self.digest.update(b'D\x00'+path.encode()+b'\x00')
                    self.walk(fd, out, path, dependencies, depth+1)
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
            self.digest.update(b'F\x00'+path.encode()+b'\x00'+str(info.st_size).encode()+b'\x00')
            if dst is not None:
                out = stack.enter_context(os.fdopen(os.open(name, NEW_FILE, 0o700 if info.st_mode & 0o100 else 0o600, dir_fd=dst), 'wb'))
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


def framework(name):
    normalized = re.sub(r'[-_.]+', '-', name.lower())
    return normalized in {'torch', 'torchvision', 'torchaudio', 'triton'} or normalized.startswith('nvidia-')


def packages(project):
    try:
        from packaging.requirements import Requirement, InvalidRequirement
    except ImportError:
        # On the pinned training image the minimal /opt/py313 interpreter
        # can have only pip's bundled PEP 508 parser installed.
        from pip._vendor.packaging.requirements import Requirement, InvalidRequirement
    try:
        with child_file(project, 'requirements.txt') as f:
            regular(f.fileno())
            data = f.read(16385)
    except FileNotFoundError:
        raise Reject('requirements_missing') from None
    if len(data) > 16384:
        raise Reject('bad_requirements')
    try:
        lines = data.decode('utf-8-sig').splitlines()
    except UnicodeDecodeError:
        raise Reject('bad_requirements') from None
    requested = {}
    count = 0
    for line_no, text in enumerate(lines, start=1):
        line = text.split('#')[0].strip()
        if not line:
            continue
        count += 1
        try:
            if count > 80 or not PACKAGE.fullmatch(line):
                raise InvalidRequirement()
            requirement = Requirement(line)
        except InvalidRequirement:
            print(f'requirements.txt 第 {line_no} 行格式有误', flush=True)
            raise Reject('bad_requirements') from None
        key = re.sub(r'[-_.]+', '-', requirement.name.lower())
        if key in requested:
            requirement.specifier &= requested[key][1].specifier
        requested[key] = (line_no, requirement)
    wanted = []
    for line_no, requirement in requested.values():
        try:
            installed = importlib.metadata.version(requirement.name)
            if not requirement.specifier or requirement.specifier.contains(installed, prereleases=True):
                continue
        except importlib.metadata.PackageNotFoundError:
            pass
        if framework(requirement.name):
            print(f'requirements.txt 第 {line_no} 行与训练环境冲突', flush=True)
            raise Reject('incompatible_base')
        wanted.append(str(requirement))
    return wanted


def install(project, run, tree):
    wanted = packages(project)
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        if wanted:
            print('正在准备训练依赖', flush=True)
            cmd = [sys.executable, '-I', '-B', '-m', 'pip', '--isolated', '--disable-pip-version-check',
                   'install', '--target', tmp, '--only-binary=:all:', '--no-compile', '--no-cache-dir',
                   '--index-url', INDEX, '--cert', '/etc/lab-index/ca.crt', '--retries', '1',
                   '--timeout', '20', *wanted]
            try:
                subprocess.run(cmd, cwd='/tmp', timeout=225, check=True)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                raise Reject('dependency_failed')
            # A transitive dependency must not shadow the selected CUDA stack.
            for dist in importlib.metadata.distributions(path=[tmp]):
                if framework(dist.metadata.get('Name', '')):
                    raise Reject('incompatible_base')
        with folder(run,'packages',True) as dest:
            src = os.open(tmp,D_FLAGS)
            try:
                tree.walk(src,dest,'packages',True)
            finally:
                os.close(src)


# Check syntax in the training interpreter without executing project code,
# importing it or trusting its encoding modules. A malformed source cannot
# exhaust the copier. Never forward compiler output, paths or source lines.
CHECK_ENTRY = """
import ast, hashlib, resource, sys
resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))
source = sys.stdin.buffer.read()
try:
    tree = compile(source, '<entry>', 'exec', ast.PyCF_ONLY_AST, dont_inherit=True)
    if not tree.body:
        print('empty')
    else:
        compile(tree, '<entry>', 'exec', dont_inherit=True)
        print(hashlib.sha256(source).hexdigest())
except (SyntaxError, ValueError) as exc:
    print('syntax', getattr(exc, 'lineno', 0) or 0)
"""


def check_script(project, script, *, expected=None):
    try:
        with child_file(project, script) as entry:
            regular(entry.fileno())
            if expected is not None:
                if hashlib.file_digest(entry, 'sha256').hexdigest() != expected:
                    raise Reject('project_changed')
                return
            proc = subprocess.run(
                [sys.executable, '-I', '-S', '-B', '-c', CHECK_ENTRY],
                stdin=entry, cwd='/tmp', stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                check=True, timeout=12,
            )
    except (FileNotFoundError, IsADirectoryError):
        raise Reject('script_missing') from None
    except subprocess.SubprocessError:
        raise Reject('script_check_failed') from None
    result = proc.stdout.strip()
    if result == b'empty':
        raise Reject('script_empty')
    if match := re.fullmatch(rb'syntax ([0-9]{1,10})', result):
        if line := int(match[1]):
            print(f'入口脚本第 {line} 行有语法错误', flush=True)
        raise Reject('script_syntax')
    if not re.fullmatch(rb'[0-9a-f]{64}', result):
        raise Reject('script_check_failed')
    return result.decode('ascii')


def source_roots(stack, spec, root, exchange):
    """Never infer a root from user text or fall back to another volume."""
    project, source = spec.get('project_source', ''), spec.get('input_source', '')
    readonly = {'exchange': exchange, 'datasets': '/datasets', 'models': '/models'}
    if project not in ('', 'exchange') or source and (source not in readonly or not spec.get('input')):
        raise Reject('bad_path')
    roots = {'': os.open(root, D_FLAGS)}
    stack.callback(os.close, roots[''])
    for name in {project, source} - {''}:
        fd = os.open(readonly[name], D_FLAGS)
        stack.callback(os.close, fd)
        if not os.fstatvfs(fd).f_flag & os.ST_RDONLY:
            raise Reject('unsafe_file')
        roots[name] = fd
    return roots


def project_directory(stack, root, spec):
    if not spec.get('single_file'):
        return stack.enter_context(folder(root, spec['project'])), None
    names = parts(spec['project'])
    entry = names.pop()
    if (spec.get('requirements') or spec.get('project_source') == 'example' or
            entry != spec['script'] or not entry.endswith('.py') or PRIVATE.search(entry)):
        raise Reject('bad_path')
    parent = stack.enter_context(folder(root, '/'.join(names))) if names else root
    return parent, entry


def stage_example(stack, spec, example):
    """Use the same copier, syntax checks and digest as a student project."""
    entry = spec['script']
    if not example or spec['project'] != 'linear' or entry not in ('train.py', 'train_ddp.py'):
        raise Reject('bad_path')
    path = stack.enter_context(tempfile.TemporaryDirectory(dir='/tmp'))
    os.mkdir(path + '/linear', 0o700)
    with open(path + '/linear/' + entry, 'xb') as out:
        out.write(example.encode('utf-8'))
    fd = os.open(path, D_FLAGS)
    stack.callback(os.close, fd)
    return fd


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


AUTO = re.compile(r'(last|latest|checkpoint|(?:checkpoint|step|epoch)[_-]([0-9]{1,18}))'
                  r'(\.(?:pt|pth|ckpt|safetensors|bin|pth\.tar|fsdp\.zip))', re.I)
STEP_DIR = re.compile(r'checkpoint-([0-9]{1,18})')


SHARD = re.compile(r'-[0-9]+-of-[0-9]+\.(?:pt|pth|ckpt|safetensors|bin|pth\.tar)$', re.I)
TRAINER_PART = re.compile(r'(?:pytorch_model|model|adapter_model)\.(?:bin|safetensors)|'
                          r'(?:optimizer|scheduler|scaler)\.pt|rng_state(?:_[0-9]+)?\.pth', re.I)


def checkpoint_component(relative):
    directory, name = os.path.split(relative)
    return bool(SHARD.search(name) or
                (STEP_DIR.fullmatch(os.path.basename(directory)) and TRAINER_PART.fullmatch(name)))


def auto_checkpoint(project, initial):
    # A step number only orders checkpoints in the same family. Modification
    # times and directory iteration order say nothing about training progress.
    choices = {}
    for prefix in ('', 'outputs', 'checkpoints'):
        with contextlib.ExitStack() as stack:
            try:
                directory = stack.enter_context(folder(project, prefix)) if prefix else project
            except FileNotFoundError:
                continue
            with os.scandir(directory) as entries:
                for i, item in enumerate(entries):
                    if i >= MAX_FILES:
                        raise Reject('checkpoint_ambiguous')
                    step = STEP_DIR.fullmatch(item.name)
                    file = AUTO.fullmatch(item.name)
                    if not step and not file:
                        continue
                    relative = os.path.join(prefix, item.name)
                    if 'project/' + relative in initial:
                        continue
                    number = step[1] if step else file[2]
                    family = re.sub('[0-9]+', '#', item.name)
                    key = (prefix, family)
                    seq = int(number) if number else 0
                    if len(choices) and key not in choices:
                        raise Reject('checkpoint_ambiguous')
                    prev = choices.get(key)
                    if prev and prev[0] == seq:
                        raise Reject('checkpoint_ambiguous')
                    if not prev or prev[0] < seq:
                        choices[key] = (seq, relative)
    if not choices:
        raise Reject('checkpoint_missing')
    return next(iter(choices.values()))[1]


def file_hash(directory, name, readonly):
    with child_file(directory, name) as f:
        fd = f.fileno()
        before = regular(fd)
        if before.st_size <= 0 or (readonly and not os.fstatvfs(fd).f_flag & os.ST_RDONLY):
            raise Reject('checkpoint_invalid')
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
        after = regular(fd)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise Reject('checkpoint_changed')
        return before.st_size, digest


WEIGHT_FILE = re.compile(r'(pytorch_model|model|adapter_model)(?:-([0-9]+)-of-([0-9]+))?'
                         r'\.(bin|safetensors)(\.index\.json)?')


def complete_weights(names):
    """Check Trainer file sets without interpreting untrusted checkpoint bytes."""
    whole, indexes, shards = set(), set(), {}
    for name in names:
        match = WEIGHT_FILE.fullmatch(name)
        if not match:
            continue
        stem, part, total, ext, index = match.groups()
        family = (stem, ext)
        if index:
            if part:
                return False
            indexes.add(family)
        elif not part:
            whole.add(family)
        else:
            # No range allocation based on a user-supplied shard count.
            number, count = int(part), int(total)
            expected, found = shards.setdefault(family, (count, set()))
            if count != expected or not 1 <= number <= count or number in found:
                return False
            found.add(number)
    return (bool(whole or shards) and not whole & indexes and indexes == shards.keys()
            and all(len(found) == count for count, found in shards.values()))


def fingerprint(project, relative, *, mounted=False):
    # No pickle or model deserialization in trusted code. For a Trainer
    # directory verify every file, including optimizer, scheduler and shards.
    if checkpoint_component(relative):
        raise Reject('checkpoint_invalid')
    name = os.path.basename(relative)
    path = name if mounted else relative
    if not STEP_DIR.fullmatch(name):
        size, digest = file_hash(project, path, mounted)
        return dict(path=relative, bytes=size, sha256=digest)
    with folder(project, path) as fd:
        if mounted and not os.fstatvfs(fd).f_flag & os.ST_RDONLY:
            raise Reject('checkpoint_changed')
        names = set()
        with os.scandir(fd) as files:
            for item in files:
                if (len(names) >= 2048 or PRIVATE.search(item.name)
                        or not item.is_file(follow_symlinks=False)):
                    raise Reject('checkpoint_invalid')
                parts(item.name)
                names.add(item.name)
        if not {'trainer_state.json', 'optimizer.pt', 'scheduler.pt'} <= names or not complete_weights(names):
            raise Reject('checkpoint_invalid')
        tree = hashlib.sha256()
        total = 0
        for n in sorted(names):
            size, digest = file_hash(fd, n, mounted)
            tree.update(n.encode() + b'\x00' + bytes.fromhex(digest))
            total += size
        return dict(path=relative, bytes=total, sha256=tree.hexdigest(), directory=True)


@contextlib.contextmanager
def checkpoint_errors():
    try:
        yield
    except FileNotFoundError:
        raise Reject('checkpoint_missing') from None
    except (IsADirectoryError, NotADirectoryError):
        raise Reject('checkpoint_invalid') from None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise Reject('checkpoint_invalid') from None
        raise


def resume_source(stack, home, request, task):
    parent = request['job_id']
    if parent == task or str(uuid.UUID(parent)) != parent:
        raise Reject('bad_path')
    with checkpoint_errors():
        run = stack.enter_context(folder(home, 'LabRuns/' + parent))
        project = stack.enter_context(folder(run, 'project'))
        return run, project, read_index(run)


def select_checkpoint(project, request, initial):
    with checkpoint_errors():
        relative = request.get('path')
        if not relative:
            if initial is None:
                raise Reject('checkpoint_ambiguous')
            relative = auto_checkpoint(project, initial)
        if any(PRIVATE.search(n) for n in parts(relative)):
            raise Reject('checkpoint_invalid')
        return fingerprint(project, relative)


def preview_project(spec, src, single, slot, include, prior, expected):
    # For continuation, hash the source + saved dependencies before creating
    # any output. The second digest during copying guards concurrent edits.
    preview = Tree(slot, preflight_script=spec['script'], include=include,
                   check_contents=prior is not None)
    try:
        preview.project(src, single=single)
        if prior is not None and spec.get('requirements'):
            with folder(prior, 'packages') as old:
                preview.walk(old, None, 'packages', True)
    except (FileNotFoundError, Reject) as exc:
        if prior is not None and (isinstance(exc, FileNotFoundError) or str(exc) == 'script_missing'):
            raise Reject('resume_project_changed') from None
        if isinstance(exc, FileNotFoundError):
            raise Reject('script_missing' if single else 'project_changed') from None
        raise
    if prior is not None and preview.digest.hexdigest() != expected:
        raise Reject('resume_project_changed')
    if prior is not None and include is None and preview.index is not None:
        include = decode_index(preview.index)
    return preview.bytes, include


def prepare(spec, task, root='/source', exchange='/exchange', example=None, expected=None):
    with contextlib.ExitStack() as stack:
        if spec.get('project_source') == 'example':
            roots = source_roots(stack, {}, root, exchange)
            roots['example'] = stage_example(stack, spec, example)
        else:
            roots = source_roots(stack, spec, root, exchange)
        home = roots['']
        if not str(uuid.UUID(task)) == task:
            raise Reject('bad_path')
        # A whole public library is already open and checked read-only in
        # source_roots. Never apply this shortcut to Home or Exchange.
        library_root = spec.get('input_source') in ('datasets', 'models') and spec.get('input') == '.'
        if spec.get('input') and not library_root:
            with folder(roots[spec.get('input_source', '')], spec['input']):
                pass
        slot = input_slot(spec)
        prior = include = proof = None
        if request := spec.get('resume'):
            if not expected:
                raise Reject('resume_project_changed')
            prior, previous, include = resume_source(stack, home, request, task)
        if include is not None:
            src, single = previous, spec['script'] if spec.get('single_file') else None
        else:
            src, single = project_directory(stack, roots[spec.get('project_source', '')], spec)
        required, initial = preview_project(spec, src, single, slot, include, prior, expected)
        if request:
            proof = select_checkpoint(previous, request, initial)
        script_digest = check_script(src, spec['script'])
        if spec.get('requirements'):
            packages(src)
        space = os.fstatvfs(home)
        if required > space.f_bavail * space.f_frsize:
            raise Reject('storage_full')
        with contextlib.suppress(FileExistsError):
            os.mkdir('LabRuns', 0o700, dir_fd=home)
        with folder(home, 'LabRuns') as parent, folder(parent, task, True) as run, folder(run, 'project', True) as dest:
            tree = Tree(slot, include=include)
            tree.project(src, dest, single=single)
            check_script(dest, spec['script'], expected=script_digest)
            if spec.get('requirements'):
                if prior is None:
                    install(dest, run, tree)
                else:
                    with folder(prior, 'packages') as old, folder(run, 'packages', True) as new:
                        tree.walk(old, new, 'packages', True)
            contract = tree.digest.hexdigest()
            if proof and expected != contract:
                raise Reject('resume_project_changed')
            write_index(run, tree.index)
            if proof:
                return json.dumps(dict(contract=contract, checkpoint=proof), ensure_ascii=False)
            return contract


def verify(spec, contract, root='/run/lab'):
    run = os.open(root, D_FLAGS)
    try:
        tree = Tree(input_slot(spec))
        with folder(run, 'project') as src:
            tree.project(src)
        if spec.get('requirements'):
            with folder(run, 'packages') as src:
                tree.walk(src,None,'packages',True)
        if contract != tree.digest.hexdigest():
            raise Reject('project_changed')
    finally:
        os.close(run)


def training_command(spec, env, group=None):
    """Launch once unless the author explicitly requested one process per GPU."""
    count = spec.get('gpu_count', 1)
    launcher = spec.get('launcher', 'python')
    if type(count) is not int or not 1 <= count <= 8:
        raise Reject('bad_launch')
    args = [spec['script'], *(spec.get('args') or [])]
    hosts = spec.get('node_count', 1)
    if hosts == 2:
        if (not group or group.get('rank') not in (0, 1) or count % 2
                or launcher != 'torchrun'):
            raise Reject('bad_launch')
        try:
            ip = ipaddress.IPv4Address(env.pop('LAB_COORDINATOR_IP'))
        except (ValueError, KeyError) as exc:
            raise Reject('bad_launch') from exc
        if not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
            raise Reject('bad_launch')
        env.update(NCCL_SOCKET_IFNAME='=eth0', GLOO_SOCKET_IFNAME='eth0',
                   NCCL_IB_DISABLE='1', OMP_NUM_THREADS='1')
        return [sys.executable, '-I', '-B', '-m', 'torch.distributed.run',
                '--nnodes=2', f'--nproc-per-node={count//2}', '--max-restarts=0',
                '--rdzv-backend=static', '--node-rank='+str(group['rank']),
                '--master-addr='+str(ip), '--master-port=29500', *args]
    if group is not None or hosts != 1:
        raise Reject('bad_launch')
    if launcher == 'python':
        return [sys.executable, '-u', '-B', *args]
    if launcher != 'torchrun' or count < 2:
        raise Reject('bad_launch')

    # Each Job has a private network namespace. A static loopback rendezvous
    # needs no DNS, service, open port on the host or cluster network changes.
    # Isolate the launcher from project modules. Workers still see packages.
    env.update(NCCL_SOCKET_IFNAME='=lo', GLOO_SOCKET_IFNAME='lo',
               NCCL_IB_DISABLE='1', OMP_NUM_THREADS='1')
    return [sys.executable, '-I', '-B', '-m', 'torch.distributed.run',
            '--nnodes=1', f'--nproc-per-node={count}', '--max-restarts=0',
            '--rdzv-backend=static', '--master-addr=127.0.0.1', '--master-port=29500', *args]


def device_header(spec, profile, group=None):
    """Check the GPUs visible inside this Pod before starting student code."""
    try:
        output = subprocess.check_output([
            'nvidia-smi', '--query-gpu=name,memory.total,driver_version,compute_cap',
            '--format=csv,noheader,nounits',
        ], text=True, timeout=10, stderr=subprocess.DEVNULL)
        cards = [[v.strip() for v in line.split(',')] for line in output.splitlines()]
        if len(cards) != spec['gpu_count'] // spec.get('node_count', 1) or not cards:
            raise Reject('gpu_mismatch')
        for name, memory, driver, compute in cards:
            if (name != profile['product'] or int(memory) < profile['visible_memory_mib']
                    or compute != profile['compute_capability']
                    or not re.fullmatch(r'[0-9]+[.][0-9]+(?:[.][0-9]+)?', driver)
                    or driver != cards[0][2] or (group and driver != group['driver'])):
                raise Reject('gpu_mismatch')
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise Reject('gpu_mismatch') from exc
    return (f"{len(cards)} × {name} · {memory} MiB/GPU · SM {compute} · NVIDIA {driver}\n"
            f"Python {sys.version.split()[0]} · PyTorch {profile['pytorch']} · CUDA {profile['cuda']} · "
            f"cuDNN {profile['cudnn']} · {spec.get('launcher', 'python')}\n").encode()


def relay(process, log, console):
    """Wait for the selected Python or torchrun command, not inherited writers.

    The launcher owns the container lifetime. Once it exits, a background
    logger must not keep the GPU busy. Drain at most one Linux pipe capacity
    so queued final output survives even if another writer is still active.
    """
    pipe = process.stdout

    def forward(limit=32768):
        block = pipe.read1(min(limit, 32768))
        if not block:
            return 0
        log.write(block)
        log.flush()
        console.write(block)
        console.flush()
        return len(block)

    with selectors.DefaultSelector() as events:
        events.register(pipe, selectors.EVENT_READ)
        while process.poll() is None:
            if events.select(timeout=0.25) and not forward():
                # A script is also allowed to close stdout before it finishes.
                return process.wait()

    remaining = fcntl.fcntl(pipe.fileno(), fcntl.F_GETPIPE_SZ)
    os.set_blocking(pipe.fileno(), False)
    while remaining:
        count = forward(remaining)
        if not count:
            break
        remaining -= count
    return process.returncode


def resume_arguments(request, proof, env, root='/resume'):
    if not request and proof is None:
        return []
    if not request or not proof or request.get('path', proof['path']) != proof['path']:
        raise Reject('checkpoint_changed')
    try:
        fd = os.open(root, D_FLAGS)
        try:
            actual = fingerprint(fd, proof['path'], mounted=True)
        finally:
            os.close(fd)
    except (OSError, Reject, ValueError):
        raise Reject('checkpoint_changed') from None
    if actual != proof:
        raise Reject('checkpoint_changed')
    path = os.path.join(root, os.path.basename(proof['path']))
    env.update(LAB_RESUME_CHECKPOINT=path, LAB_RESUME_SHA256=proof['sha256'],
               LAB_RESUME_JOB_ID=request['job_id'])
    return [] if request['argument'] == 'env' else [request['argument'], path]


def train(spec, contract, root='/run/lab', hardware=None, group=None, checkpoint=None):
    if spec.get('input'):
        # The user program sees only the selected directory, even if the
        # project came from a different disk. Refuse a writable substitute.
        fd = os.open('/input', D_FLAGS)
        try:
            if not os.fstatvfs(fd).f_flag & os.ST_RDONLY:
                raise Reject('project_changed')
        finally:
            os.close(fd)
    verify(spec,contract,root)
    env = dict(os.environ, HOME='/tmp', PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1')
    if spec.get('requirements'):
        env['PYTHONPATH'] = root+'/packages'
    command = training_command(spec, env, group)
    command.extend(resume_arguments(spec.get('resume'), checkpoint, env))
    console = '/console-peer.log' if group and group['rank'] else '/console.log'
    with os.fdopen(os.open(root+console, NEW_FILE, 0o600), 'wb') as log:
        if hardware:
            header = device_header(spec, hardware, group)
            log.write(header)
            log.flush()
            sys.stdout.buffer.write(header)
            sys.stdout.buffer.flush()
        if checkpoint:
            info = ('续训输入 ' + checkpoint['path'] + ' · SHA-256 ' + checkpoint['sha256'] + '\n').encode()
            log.write(info)
            log.flush()
            sys.stdout.buffer.write(info)
            sys.stdout.buffer.flush()
        process = subprocess.Popen(command, cwd=root+'/project', env=env, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, start_new_session=True)

        def stop(*_):
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGTERM)

        previous = signal.signal(signal.SIGTERM, stop)
        try:
            code = relay(process, log, sys.stdout.buffer)
        finally:
            signal.signal(signal.SIGTERM, previous)
            process.stdout.close()
            if process.poll() is None:
                # A full results disk or a disconnected console can abort relay
                # before the launcher exits. Reap it even if it ignores SIGTERM.
                stop()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=2)
        return code if code >= 0 else 128 - code


def main():
    os.umask(0o077)
    args = json.loads(base64.b64decode(sys.argv[1], validate=True))
    phase, spec = args['phase'],args['spec']
    remaining = int(args['deadline'] - time.time())
    if remaining <= 0:
        return 124
    signal.signal(signal.SIGALRM, lambda *_: os._exit(124))
    signal.alarm(remaining)
    try:
        if phase == 'prepare':
            contract = prepare(spec, args['id'], example=args.get('example'), expected=args.get('contract'))
            with open('/dev/termination-log','w') as out:
                out.write(contract)
            print('已准备项目副本', flush=True)
            return 0
        if phase == 'train':
            return train(spec, args['contract'], hardware=args.get('hardware'), group=args.get('group'),
                         checkpoint=args.get('checkpoint'))
        raise Reject('bad_phase')
    except Reject as e:
        reason = str(e)
    except OSError as e:
        reason = {errno.ENOENT:'directory_missing', errno.ELOOP:'unsafe_file', errno.ENOTDIR:'unsafe_file',
                   errno.ENOSPC:'storage_full', errno.EDQUOT:'storage_full',errno.EEXIST:'output_exists'}.get(e.errno,'storage_error')
    except (ValueError, UnicodeError):
        reason = 'bad_path'
    # Only trusted preparation exit diagnostics are consumed by the controller.
    with open('/dev/termination-log','w') as out:
        out.write(reason)
    print('任务启动失败' if phase == 'train' else '准备任务失败', reason, flush=True)
    return 65


if __name__=='__main__':
    raise SystemExit(main())
