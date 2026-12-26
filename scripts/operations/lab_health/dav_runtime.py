"""Cross-check running file delivery against verified, active ReplicaSet templates.

This projection only reads pod status, storage claims and release references.
The Runtime controller still validates the complete templates and ownership.
"""

from collections import Counter
from dataclasses import dataclass, replace

from exchange_images import DAV_IMAGE


@dataclass(frozen=True)
class Serving:
    namespace: str
    storage: str
    phase: str
    deleting: str
    ready: str
    containers: str
    image: str
    command: str
    installer: str
    packed: str
    digest: str
    home: str
    exchange: str
    claims: str
    home_path: str
    exchange_path: str


POD_FIELDS = [
    '.metadata.namespace',
    r'.metadata.labels.lab\.example/storage-id',
    '.status.phase',
    '.metadata.deletionTimestamp',
    '.status.conditions[?(@.type=="Ready")].status',
    '.spec.containers[*].name',
    '.spec.containers[*].image',
    '.spec.containers[*].command[*]',
    '.spec.initContainers[*].name',
    '.spec.initContainers[?(@.name=="install-release")].command[-2]',
    '.spec.initContainers[?(@.name=="install-release")].command[-1]',
    '.spec.volumes[?(@.name=="personal")].persistentVolumeClaim.claimName',
    '.spec.volumes[?(@.name=="exchange")].persistentVolumeClaim.claimName',
    '.spec.volumes[*].persistentVolumeClaim.claimName',
    '.spec.containers[*].volumeMounts[?(@.name=="personal")].mountPath',
    '.spec.containers[*].volumeMounts[?(@.name=="exchange")].mountPath',
]


def projected(kube):
    for row in kube.rows('pods', POD_FIELDS, '-A', '-l', 'app=lab-exchange-dav'):
        pod = Serving(*row)
        # Kubernetes does not require the volumes to appear in declaration order.
        yield replace(pod, claims=' '.join(sorted(pod.claims.split())))


def matches(kube, replicas, combined, projects):
    actual = Counter(projected(kube))
    expected = Counter()
    for namespace, owner, _, desired, _, _, digest, home in replicas:
        if desired == '0':
            continue
        sid = owner.removeprefix('exchange-dav-')
        # Exchange alone uses the compiled-in image entrypoint. Both layouts
        # exposing projects install a pinned binary over the same base image.
        project_only = digest == projects['digest']
        source = projects if project_only else combined
        command = projects['pod']['containers'][0]['command'] if project_only else combined['command']
        exchange = '' if project_only else 'exchange-' + sid
        pod = Serving(
            namespace=namespace,
            storage=sid,
            phase='Running',
            deleting='',
            ready='True',
            containers='dav',
            image=DAV_IMAGE,
            command=' '.join(command) if home else '',
            installer='install-release' if home else '',
            packed=source['packed'] if home else '',
            digest=digest,
            home=home,
            exchange=exchange,
            claims=' '.join(sorted(filter(None, (exchange, home)))),
            home_path='/personal' if home else '',
            exchange_path='/data' if exchange else '',
        )
        expected[pod] += 1
    return expected == actual
