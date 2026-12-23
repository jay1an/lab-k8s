"""Clean only a recorded private probe namespace, matching both image and job."""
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


def clean(ns, image_id, digest):
    if ns not in ctr('', 'namespaces', 'list', '-q').split():
        return
    ref = 'lab.local/personal@' + digest
    cid = 'r57-probe-' + image_id
    containers = [r.split() for r in ctr(ns, 'containers', 'list').splitlines()[1:] if r.strip()]
    tasks = ctr(ns, 'tasks', 'list', '-q').split()
    images = [r.split() for r in ctr(ns, 'images', 'list').splitlines()[1:] if r.strip()]
    if any(len(r)<2 or r[:2]!=[cid,ref] for r in containers) or (tasks and (tasks!=[cid] or not containers)):
        raise RuntimeError('unexpected container or task, stopped before cleanup')
    if any(len(r)<3 or r[2]!=digest for r in images):
        raise RuntimeError('unexpected image target, stopped before cleanup')
    print('cleanup',ns,'tasks',len(tasks),'containers',len(containers),'references',len(images))
    if tasks:
        if sp.run(SUDO+['--namespace',ns,'tasks','delete','--force',cid],timeout=30).returncode:
            if cid in ctr(ns,'tasks','list','-q').split():
                raise RuntimeError('probe task still present')
    if containers and cid in ctr(ns,'containers','list','-q').split():
        ctr(ns,'containers','delete',cid)
    if images:
        ctr(ns,'images','rm','--sync',*[row[0] for row in images],timeout=90)
    # Unreferenced snapshots and blobs are collected asynchronously. No global pruning.
    for delay in [0,1,2,4,8,12]:
        time.sleep(delay)
        if not ctr(ns,'content','list','-q').strip() and not ctr(ns,'snapshots','list').splitlines()[1:]:
            break
    ctr('','namespaces','rm',ns)
    print('PASS removed',ns)


def recover(state, image_id, digest):
    record=state/'probe-namespace.json'
    clean(OLD,image_id,digest)
    if record.exists():
        prior=json.loads(record.read_text())
        if prior['image']!=image_id or prior['digest']!=digest:
            raise RuntimeError('prior probe identity changed')
        clean(prior['namespace'],image_id,digest)
        record.unlink()
    return record
