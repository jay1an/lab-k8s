"""Render and check the DAV endpoint for exactly one experiment volume."""

import base64
from dataclasses import dataclass
import json
import sys
import time
from urllib.parse import urlsplit

import yaml

from student_control import LAB, OPS, ROOT, STATE, Guard, check, get, pin, private
from student_disks import Experiment, retained
from student_identity import namespace

sys.path[:0] = [str(OPS), str(ROOT / 'deploy/coder-candidate/r50/cloud/tools')]
import dav_artifact
import dav_tls
import exchange_ctl
from exchange_images import DAV_IMAGE
from lab_health import dav
from compute_fleet import COMPUTE
import controller_contract

OPTIONS = ROOT / dav_artifact.SOURCE / 'examples/options.production.json'
LAYOUT = json.loads((ROOT / dav_artifact.LAYOUTS / 'release.json').read_bytes())


def checked_controller():
    deployment = get('deployment', 'lab-runtime', 'lab-runtime-system')
    meta, status = deployment['spec']['template']['metadata'], deployment['status']
    digest = meta.get('annotations', {}).get(LAB + 'binary-sha256')
    try:
        controller_contract.verify(ROOT, STATE, digest)
    except (OSError, RuntimeError, ValueError) as exc:
        raise Guard('unavailable', retry=True) from exc
    check(
        status['observedGeneration'] == deployment['metadata']['generation']
        and status.get('availableReplicas') == status.get('updatedReplicas') == status.get('replicas') == 1,
        'unavailable',
        retry=True,
    )
    for node in sorted(COMPUTE):
        images = get('node', node)['status']['images']
        check(any(LAYOUT['init']['image'] in image['names'] for image in images), 'unavailable', retry=True)


def home(job):
    claim = 'home-' + job.owner.replace('-', '')
    annotations = namespace(job.owner)['metadata']['annotations']
    check(
        annotations.get(LAB + 'home-ready') == 'true'
        and annotations.get(LAB + 'home-claim') == claim
        and job.task['volume'],
        'storage',
    )
    return claim, retained(job.owner, claim, 'home', job.task['volume'])


def normalized_deployment(value):
    """Pin defaults reported by the API without changing the signed input files."""
    pod = value['spec']['template']['spec']
    (app,) = pod['containers']
    check(app['image'] == DAV_IMAGE and app['name'] == 'dav', 'changed')
    app['resources']['limits']['cpu'] = '1'
    pod.update(dnsPolicy='ClusterFirst', restartPolicy='Always', schedulerName='default-scheduler')
    app.update(terminationMessagePath='/dev/termination-log', terminationMessagePolicy='File')
    for probe in ('livenessProbe', 'readinessProbe'):
        app[probe].setdefault('successThreshold', 1)
    for volume in pod['volumes']:
        if 'secret' in volume:
            volume['secret'].setdefault('defaultMode', 0o644)
    return value


@dataclass(frozen=True)
class Backend:
    disk: Experiment
    volume: str

    @property
    def state(self):
        return self.disk.directory / 'dav'

    @property
    def tls(self):
        return self.disk.directory / 'dav-tls'

    @property
    def dns(self):
        return f'{self.disk.name}.{self.disk.ns}.svc'

    def storage(self):
        disk = self.disk
        check(disk.phase() == 'ready' and disk.volume() == (self.volume, 'pvc-' + self.volume), 'storage')
        pin(disk.directory / 'volume.json', disk.anchor(self.volume))

    def prepare(self, *, create):
        self.storage()
        disk = self.disk
        ready = disk.directory / 'ready.json'
        anchor = disk.directory / 'expected.json'
        identity = dict(binding=disk.binding, namespace=disk.ns)
        proof = disk.exchange(self.volume)
        pin(ready, dict(**identity, ready=dict(exchange=proof)))
        pin(anchor, dict(**identity, exchange=proof))
        if create and not self.state.exists():
            exchange_ctl.render_single(ready, anchor, OPTIONS, self.state)
        private(self.state, True)
        check(exchange_ctl.verify_single(self.state, ready, anchor)['ok'], 'storage')
        if create and not self.tls.exists():
            dav_tls.initialize(self.tls, dav_tls.issue(disk.sid, disk.ns))
        if self.tls.exists():
            private(self.tls, True)
            for name in ('ca.pem', 'tls.crt', 'tls.key'):
                private(self.tls / name)
            if create:
                dav.inspect(
                    dav.Endpoint(disk.ns, disk.sid, str(disk.generation)), self.tls, int(time.time())
                )
        else:
            check(
                not self.tls.is_symlink()
                and not get('secret', 'exchange-dav-tls-' + disk.sid, disk.ns, optional=True),
                'credentials',
            )

    def manifest(self, name):
        return yaml.safe_load((self.state / 'manifests' / (name + '.yaml')).read_bytes())

    def parts(self):
        yield self.manifest('networkpolicy-dav')
        yield self.manifest('networkpolicy-cloud')
        for kind, files in (
            ('auth', [self.state / 'auth.json']),
            ('tls', [self.tls / 'tls.crt', self.tls / 'tls.key']),
        ):
            if kind == 'tls' and not self.tls.exists():
                continue
            meta = dict(name='exchange-dav-' + kind + '-' + self.disk.sid, namespace=self.disk.ns)
            yield dict(
                apiVersion='v1',
                kind='Secret',
                metadata=meta,
                type='Opaque',
                immutable=kind == 'tls',
                data={p.name: base64.b64encode(p.read_bytes()).decode() for p in files},
            )
        yield self.manifest('service')

    def deployment(self, personal=None):
        result = normalized_deployment(self.manifest('deployment'))
        if personal:
            check(personal[1] != 'pvc-' + self.volume, 'storage')
            result['spec'] = dav_artifact.attach_home(result['spec'], personal, LAYOUT)
        return result

    def workload(self, job):
        """Return the full verified manifest and whether Home is currently visible."""
        current = get('deployment', self.disk.name, self.disk.ns, optional=True)
        if not current:
            return None, False
        attached = 'initContainers' in current['spec']['template']['spec']
        expected = self.deployment(home(job) if attached else None)
        checked = self.disk.find(expected)
        check(checked and checked['metadata']['uid'] == current['metadata']['uid'], 'changed')
        return checked, attached

    def probe_data(self):
        plan = json.loads((self.state / 'plan.json').read_bytes())
        creds = json.loads((self.state / 'nextcloud-credential.json').read_bytes())
        url = plan['nextcloud']['url']
        address = urlsplit(url)
        check(
            address.scheme == 'https'
            and address.netloc == self.dns + ':8443'
            and creds['username'] == self.disk.cloud_user,
            'identity',
        )
        return [(self.tls / 'ca.pem').read_text(), url, creds['username'], creds['password']]
