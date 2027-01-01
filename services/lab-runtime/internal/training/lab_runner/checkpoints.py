"""Choose and verify immutable resume inputs without deserializing model data."""

import contextlib
import errno
import hashlib
import os
import re
import uuid

from .paths import D_FLAGS, PRIVATE, Reject, child_file, folder, parts, regular
from .snapshot import MAX_FILES, read_index

AUTO = re.compile(
    r'(last|latest|checkpoint|(?:checkpoint|step|epoch)[_-]([0-9]{1,18}))'
    r'(\.(?:pt|pth|ckpt|safetensors|bin|pth\.tar|fsdp\.zip))',
    re.I,
)
STEP_DIR = re.compile(r'checkpoint-([0-9]{1,18})')


SHARD = re.compile(r'-[0-9]+-of-[0-9]+\.(?:pt|pth|ckpt|safetensors|bin|pth\.tar)$', re.I)
TRAINER_PART = re.compile(
    r'(?:pytorch_model|model|adapter_model)\.(?:bin|safetensors)|'
    r'(?:optimizer|scheduler|scaler)\.pt|rng_state(?:_[0-9]+)?\.pth',
    re.I,
)


def checkpoint_component(relative):
    directory, name = os.path.split(relative)
    return bool(
        SHARD.search(name)
        or (STEP_DIR.fullmatch(os.path.basename(directory)) and TRAINER_PART.fullmatch(name))
    )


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


WEIGHT_FILE = re.compile(
    r'(pytorch_model|model|adapter_model)(?:-([0-9]+)-of-([0-9]+))?'
    r'\.(bin|safetensors)(\.index\.json)?'
)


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
    return (
        bool(whole or shards)
        and not whole & indexes
        and indexes == shards.keys()
        and all(len(found) == count for count, found in shards.values())
    )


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
                if (
                    len(names) >= 2048
                    or PRIVATE.search(item.name)
                    or not item.is_file(follow_symlinks=False)
                ):
                    raise Reject('checkpoint_invalid')
                parts(item.name)
                names.add(item.name)
        if not {'trainer_state.json', 'optimizer.pt', 'scheduler.pt'} <= names or not complete_weights(
            names
        ):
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
    env.update(
        LAB_RESUME_CHECKPOINT=path, LAB_RESUME_SHA256=proof['sha256'], LAB_RESUME_JOB_ID=request['job_id']
    )
    return [] if request['argument'] == 'env' else [request['argument'], path]
