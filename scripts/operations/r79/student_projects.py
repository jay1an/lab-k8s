"""Deliver Home-only projects and results. This path never creates a PVC."""

import base64
from dataclasses import dataclass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

from student_cloud import mapped
from student_control import Guard, KUBE, LAB, OPS, ROOT, STATE, check, get, kube, uid
from student_disks import retained
from student_identity import namespace
from student_objects import Delivery

SOURCE = ROOT / 'deploy/coder-candidate/r50/cloud'
sys.path[:0] = [str(OPS), str(SOURCE / 'tools')]
import dav_artifact
import dav_tls
from exchange_ctl import service_network

LAYOUT = json.loads((ROOT / dav_artifact.LAYOUTS / 'projects.json').read_bytes())
OPTIONS = json.loads((SOURCE / 'examples/options.production.json').read_bytes())
CLOUD = ['exec', '-i', '-n', 'lab-cloud', 'cloud-0', '-c', 'app', '--', 'php', '-r']
CONFIG_PROPAGATION = 4
PARTS = {'binding.json', 'password', 'ca.pem', 'tls.crt', 'tls.key'}


def bundle(ns):
    path = ROOT / 'target/project-dav'
    data = path.read_bytes() if path.is_file() else dav_artifact.build(LAYOUT['source'], ROOT)
    return dav_artifact.checked_bundle(ns, data, LAYOUT)


def private(path, directory=False):
    info = path.lstat()
    check(
        not path.is_symlink()
        and info.st_uid == os.getuid()
        and not info.st_mode & 0o077
        and (path.is_dir() if directory else path.is_file() and info.st_nlink == 1),
        'credentials',
    )


@dataclass(frozen=True)
class ProjectService(Delivery):
    user: str
    posix: int
    handle: str

    @classmethod
    def from_job(cls, job, view):
        check(
            job.task['enrolled']
            and job.ns == 'coder-u-' + uid(job.owner)
            and view['volume'] == job.task['volume']
            and view['uid'] == job.task['uid']
            and type(view['uid']) is int
            and 200000 <= view['uid'] <= 999999
            and view['volume'] == 'pvc-' + uid(view['volume'].removeprefix('pvc-')),
            'identity',
        )
        return cls(job.owner, view['id'], mapped(job.sub), view['uid'], view['volume'])

    @property
    def folder(self):
        return STATE / 'private' / ('projects-' + self.sid)

    @property
    def claim(self):
        return 'home-' + self.owner.replace('-', '')

    @property
    def labels(self):
        return {
            'app': 'lab-exchange-dav',
            LAB + 'storage-id': self.sid,
            LAB + 'owner-id': self.owner,
            LAB + 'exchange-generation': '1',
        }

    @property
    def spec(self):
        return dav_artifact.project_spec(
            LAYOUT, sid=self.sid, uid=self.posix, claim=self.claim, handle=self.handle
        )

    def matches_pod(self, pod):
        meta, spec = pod['metadata'], pod['spec']
        return (
            meta['namespace'] == self.ns
            and not meta.get('deletionTimestamp')
            and all(meta['labels'].get(k) == v for k, v in self.labels.items())
            and all(spec.get(k) == v for k, v in self.spec.items())
            and not spec.get('ephemeralContainers')
            and not any(
                spec.get(k)
                for k in ('hostPID', 'hostIPC', 'hostNetwork', 'hostAliases', 'imagePullSecrets')
            )
            and spec.get('serviceAccountName', 'default') == 'default'
        )

    def storage(self):
        retained(self.owner, self.claim, 'home', self.handle)

    def projection(self, enabled):
        for _ in range(40):
            meta = namespace(self.owner)['metadata']
            a = meta['annotations']
            current = a.get(LAB + 'project-view-id')
            check(not current or current == self.sid, 'changed')
            if not current and not enabled:
                return
            if current and enabled:
                check(
                    meta['labels'].get(LAB + 'suspended') != 'true'
                    and meta['labels'].get('pod-security.kubernetes.io/enforce') == 'restricted'
                    and a[LAB + 'project-view-uid'] == str(self.posix)
                    and a[LAB + 'project-view-volume'] == self.handle
                    and a[LAB + 'home-ready'] == 'true'
                    and a[LAB + 'home-claim'] == self.claim
                    and a.get(LAB + 'exchange-phase', 'revoked') == 'revoked',
                    'storage',
                )
                return
            time.sleep(1)
        raise Guard('storage', retry=True)

    def material(self, create=False):
        """One atomic private directory per authorization, never shared across students."""
        path = self.folder
        private(path.parent, True)
        if create and not path.exists():
            files = dav_tls.issue(self.sid, self.ns)
            files['password'] = secrets.token_hex(32).encode()
            files['binding.json'] = json.dumps(vars(self), sort_keys=True).encode()
            dav_tls.initialize(path, files)
        if not path.exists() and not path.is_symlink():
            return None
        private(path, True)
        check({part.name for part in path.iterdir()} == PARTS, 'credentials')
        for name in PARTS:
            private(path / name)
        files = {name: (path / name).read_bytes() for name in PARTS}
        check(json.loads(files['binding.json']) == vars(self), 'changed')
        return files

    def deployment(self):
        selector = {k: self.labels[k] for k in ('app', LAB + 'storage-id')}
        meta = dict(name=self.name, namespace=self.ns, labels=self.labels)
        pod = dict(metadata=dict(labels=self.labels), spec=self.spec)
        return dict(
            apiVersion='apps/v1',
            kind='Deployment',
            metadata=meta,
            spec=dict(
                replicas=1,
                strategy=dict(type='Recreate'),
                selector=dict(matchLabels=selector),
                template=pod,
            ),
        )

    def credentials(self, files):
        auth = dict(
            storage_id=self.sid,
            generation=1,
            nc_uid=self.user,
            username=self.user,
            enabled=True,
            password_sha256=hashlib.sha256(files['password']).hexdigest(),
        )
        for kind, parts in [
            ('auth', {'auth.json': json.dumps(auth).encode()}),
            ('tls', {k: files[k] for k in ('tls.crt', 'tls.key')}),
        ]:
            name = 'exchange-dav-' + kind + '-' + self.sid
            data = {k: base64.b64encode(v).decode() for k, v in parts.items()}
            yield dict(
                apiVersion='v1',
                kind='Secret',
                immutable=True,
                type='Opaque',
                metadata=dict(name=name, namespace=self.ns, labels=self.labels),
                data=data,
            )

    def control(self, action, files=None):
        params = [
            action,
            self.user,
            None,
            self.sid,
            f'https://{self.name}.{self.ns}.svc:8443/{self.user}',
            files['password'].decode() if files else None,
            files['ca.pem'].decode() if files else None,
        ]
        program = (OPS / 'r76/views.php').read_text().removeprefix('<?php')
        result = subprocess.run(
            [*KUBE, *CLOUD, program], input=json.dumps(params).encode(), capture_output=True, timeout=55
        )
        check(result.returncode != 14, 'occupied')
        check(result.returncode == 0, 'mount', retry=result.returncode in (1, 15, 16, 19))
        return result.stdout.strip().decode()

    def running(self):
        return get('pods', ns=self.ns, selector=LAB + 'storage-id=' + self.sid)['items']

    def wait_ready(self):
        kube('-n', self.ns, 'rollout', 'status', 'deployment/' + self.name, '--timeout=90s', timeout=100)
        pods = self.running()
        check(
            len(pods) == 1
            and self.matches_pod(pods[0])
            and any(
                c['type'] == 'Ready' and c['status'] == 'True' for c in pods[0]['status']['conditions']
            ),
            'mount',
            retry=True,
        )

    def quiet(self, service):
        # A failed or unfinished launch may not have a ready Pod. Only live
        # connections matter once both Cloud views have been withdrawn.
        addresses = [service['spec']['clusterIP']] if service else []
        for pod in self.running():
            check(self.matches_pod(pod) or pod['metadata'].get('deletionTimestamp'), 'changed')
            if pod['status'].get('podIP'):
                addresses.append(pod['status']['podIP'])
        if addresses:
            check(all(ipaddress.ip_address(ip).version == 4 for ip in addresses))
            program = (OPS / 'dav_connections.php').read_text().removeprefix('<?php')
            count = kube(*CLOUD, program, data=json.dumps(addresses).encode())
            check(count.strip() == b'0', 'mount', retry=True)

    def publish(self, job):
        self.storage()
        self.projection(True)
        self.clear_publisher()
        check(self.control('preflight') in ('off', 'active'), 'mount')
        files = self.material(create=True)
        job.report('renew')
        bundle(self.ns).install(dry=False)
        service, ingress, egress = service_network(self.sid, self.ns, OPTIONS)
        for wanted in (ingress, egress, *self.credentials(files), service):
            self.ensure(wanted)
        dep = self.deployment()
        if not self.find(dep):
            self.projection(True)
            with self.publisher() as actor:
                self.ensure(dep, actor)
        self.wait_ready()
        self.storage()
        self.projection(True)
        job.report('renew')
        result = self.control('enable', files)
        check(result in ('active', 'enabled'), 'mount')
        if result == 'enabled':
            time.sleep(CONFIG_PROPAGATION)
        check(self.control('refresh') == 'active', 'mount', retry=True)

    def close(self, job):
        self.storage()
        self.clear_publisher()
        job.report('renew')
        files = self.material()
        service, ingress, egress = service_network(self.sid, self.ns, OPTIONS)
        dep = self.deployment()
        if not files:
            check(
                not self.find(dep)
                and not self.running()
                and not self.find(service)
                and all(
                    not get('secret', 'exchange-dav-' + kind + '-' + self.sid, self.ns, optional=True)
                    for kind in ('auth', 'tls')
                ),
                'credentials',
            )
        check(self.control('off') == 'off', 'mount')
        time.sleep(CONFIG_PROPAGATION)
        self.quiet(self.find(service))
        if self.find(dep):
            with self.publisher() as actor:
                self.remove(dep, actor=actor)
        for _ in range(60):
            if not self.running() and not get('deployment', self.name, self.ns, optional=True):
                break
            time.sleep(1)
        else:
            raise Guard('mount', retry=True)
        if files:
            for obj in self.credentials(files):
                self.remove(obj)
        for obj in (service, egress, ingress):
            self.remove(obj)
        self.storage()
        if files:
            check(self.material() == files, 'changed')
            # Detach the complete generation atomically. If a process dies
            # while discarding its private copy, a retry sees no partial keyset.
            with tempfile.TemporaryDirectory(prefix='.retired-', dir=self.folder.parent) as pending:
                self.folder.rename(Path(pending) / 'revoked')


def grant(job):
    view = job.projects('open')
    current = job.task.get('project_view')
    check(not current or current == view, 'changed')
    job.task['project_view'] = view
    service = ProjectService.from_job(job, view)
    service.publish(job)
    job.observed.update(projects=True, exchange=False)


def withdraw(job):
    view = job.task.get('project_view')
    if not view:
        return
    service = ProjectService.from_job(job, view)
    service.close(job)
    check(job.projects('close', view_id=service.sid) is None, 'changed')
    job.task.pop('project_view')
    job.observed.update(projects=False, exchange=False)
    service.projection(False)
