"""Private CPU pilot cleanup. Never remove unverified references or prune globally."""
import json
import re
import subprocess as sp
import time

OLD = 'lab-r57-544b42cea6a67c58'
SUDO = ['/usr/bin/sudo', '-n', '/usr/bin/ctr']


def ctr(ns, *args, timeout=45):
    if ns and not re.fullmatch('lab-r57-[a-f0-9]{16}', ns):
        raise ValueError('unexpected namespace')
    command = SUDO + (['--namespace', ns] if ns else []) + list(args)
    return sp.run(command, stdin=sp.DEVNULL, stdout=sp.PIPE, text=True,
                  check=True, timeout=timeout).stdout


def table(ns, kind, header):
    lines = [row.split() for row in ctr(ns, kind, 'list').splitlines() if row.strip()]
    if not lines or lines[0][:len(header)] != header:
        raise RuntimeError('unrecognized ' + kind + ' header')
    if any(len(row) < len(header) for row in lines[1:]):
        raise RuntimeError('incomplete ' + kind + ' row')
    return lines[1:]


def image_inventory(ns, ref, digest):
    rows = table(ns, 'images', ['REF', 'TYPE', 'DIGEST'])
    matching = [row for row in rows if row[0] == ref]
    if len(matching) > 1 or any(row[2] != digest for row in matching):
        raise RuntimeError('pinned reference changed, stopped before deletion')
    return bool(matching), [row for row in rows if row[0] != ref]


def clean(ns, image_id, digest):
    if ns not in ctr('', 'namespaces', 'list', '-q').split():
        return True
    ref = 'lab.local/personal@' + digest
    cid = 'r57-probe-' + image_id
    containers = table(ns, 'containers', ['CONTAINER', 'IMAGE'])
    tasks = ctr(ns, 'tasks', 'list', '-q').split()
    if any(row[:2] != [cid, ref] for row in containers) or (tasks and (tasks != [cid] or not containers)):
        raise RuntimeError('unexpected container or task, stopped before cleanup')
    present, other = image_inventory(ns, ref, digest)
    print('cleanup', ns, 'tasks', len(tasks), 'containers', len(containers),
          'pinned ref', present, 'other refs', len(other))
    if tasks:
        if sp.run(SUDO + ['--namespace', ns, 'tasks', 'delete', '--force', cid], timeout=30).returncode:
            if cid in ctr(ns, 'tasks', 'list', '-q').split():
                raise RuntimeError('probe task still present')
    if containers and cid in ctr(ns, 'containers', 'list', '-q').split():
        ctr(ns, 'containers', 'delete', cid)
    if present and image_inventory(ns, ref, digest)[0]:
        ctr(ns, 'images', 'rm', '--sync', ref, timeout=90)
    if other:
        # The remaining references have no recorded provenance. Leave them and
        # their namespace intact. Print only media types and short digest IDs.
        for _, media, target, *_ in other[:5]:
            print('retained', ns, 'media', ascii(media[:75]), 'target', ascii(target[:19]))
        return False
    for delay in [0, 1, 2, 4, 8, 12]:
        time.sleep(delay)
        if not ctr(ns, 'content', 'list', '-q').strip() and not ctr(ns, 'snapshots', 'list').splitlines()[1:]:
            ctr('', 'namespaces', 'rm', ns)
            print('PASS removed', ns)
            return True
    print('retained', ns, 'pending containerd garbage collection')
    return False


def finish(record, image_id, digest):
    prior = json.loads(record.read_text())
    if prior['image'] != image_id or prior['digest'] != digest:
        raise RuntimeError('prior probe identity changed')
    ns = prior['namespace']
    if clean(ns, image_id, digest):
        record.unlink()
    else:
        # Keep a distinct record so the next run cannot overwrite it.
        record.replace(record.with_name('retained-' + ns + '.json'))


def recover(state, image_id, digest, allowed=None):
    record = state / 'probe-namespace.json'
    clean(OLD, image_id, digest)
    for prior in sorted(state.glob('retained-lab-r57-*.json')):
        if allowed is not None and prior.stem.removeprefix('retained-') not in allowed:
            print('Preserved retained record outside this console')
            continue
        finish(prior, image_id, digest)
    if record.exists():
        finish(record, image_id, digest)
    return record
