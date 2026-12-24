"""Check personal disk delivery without touching Nextcloud or any user's files."""
from collections import Counter
import json
from pathlib import Path
import re

from . import check

MANIFEST = Path(__file__).resolve().parents[3] / 'services/lab-runtime/internal/davrelease/release.json'


def release():
    spec = json.loads(MANIFEST.read_bytes())
    return {key: spec[key] for key in ('source', 'digest')}


def observations(claims, rows, digest):
    home = {ns: name for ns, name, sc, phase in claims if sc == 'lab-home-longhorn' and phase == 'Bound'}
    expected = {(ns, 'exchange-dav-' + name.removeprefix('exchange-')) for ns, name, sc, phase in claims
                if sc == 'lab-exchange-longhorn' and phase == 'Bound' and name.startswith('exchange-')}
    active = Counter()
    stale = 0
    for ns, owner, deleting, desired, actual, ready, binary, claim in rows:
        # The controller validates old ReplicaSets too. Legacy exchange-only
        # history is supported, but an unknown Home build can delay accounting.
        correct = (binary == digest and claim and claim == home.get(ns)
                   and re.fullmatch(r'coder-u-[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}', ns)
                   and claim == 'home-' + ns.removeprefix('coder-u-').replace('-', ''))
        if desired == '0':
            if deleting or actual != '0' or ready not in ('', '0') or ((claim or binary) and not correct):
                stale += 1
        elif not deleting and desired == actual == ready == '1' and correct:
            active[ns, owner] += 1
        else:
            stale += 1
    complete = bool(expected) and active == Counter(expected) and not stale
    yield check('personal_files', '个人盘文件服务', complete,
                f'{len(expected)} 个网盘服务就绪，个人盘归属和版本匹配',
                '核对实验盘、个人盘挂载和副本版本，检查是否有旧版本阻塞工作区额度释放')


def personal(kube):
    claims = kube.rows('pvc', ['.metadata.namespace', '.metadata.name', '.spec.storageClassName', '.status.phase'])
    pod = '.spec.template.spec'
    rows = kube.rows('replicasets', [
        '.metadata.namespace', '.metadata.ownerReferences[?(@.controller==true)].name',
        '.metadata.deletionTimestamp', '.spec.replicas', '.status.replicas', '.status.readyReplicas',
        pod + '.initContainers[?(@.name=="install-release")].command[-1]',
        pod + '.volumes[?(@.name=="personal")].persistentVolumeClaim.claimName',
    ], '-A', '-l', 'app=lab-exchange-dav')
    yield from observations(claims, rows, release()['digest'])
