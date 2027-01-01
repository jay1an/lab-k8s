"""Prepare a bounded training copy on CPU and emit its contract for dispatch."""

import contextlib
import json
import os
import tempfile
import uuid

from .checkpoints import resume_source, select_checkpoint
from .dependencies import install, packages
from .entrypoint import check_script
from .paths import D_FLAGS, PRIVATE, Reject, folder, parts
from .snapshot import Tree, decode_index, input_slot, write_index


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
    if (
        spec.get('requirements')
        or spec.get('project_source') == 'example'
        or entry != spec['script']
        or not entry.endswith('.py')
        or PRIVATE.search(entry)
    ):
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


def preview_project(spec, src, single, slot, include, prior, expected):
    # For continuation, hash the source + saved dependencies before creating
    # any output. The second digest during copying guards concurrent edits.
    preview = Tree(slot, preflight_script=spec['script'], include=include, check_contents=prior is not None)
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
        with (
            folder(home, 'LabRuns') as parent,
            folder(parent, task, True) as run,
            folder(run, 'project', True) as dest,
        ):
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
