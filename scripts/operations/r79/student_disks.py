"""Retained student volumes. No delete or replace operations on volumes or files."""

import json
from dataclasses import dataclass
from pathlib import Path
import time

from student_control import LAB, STATE, STORAGE, check, get, uid, pin
from student_objects import Delivery
from student_cloud import mapped
from student_identity import namespace


def retained(owner, claim, kind, expected=None):
    ns = 'coder-u-' + uid(owner)
    item = get('pvc', claim, ns)
    meta, spec = item['metadata'], item['spec']
    volume = 'pvc-' + uid(meta['uid'])
    check(
        not meta.get('deletionTimestamp')
        and meta['labels'][LAB + 'owner-id'] == owner
        and item['status']['phase'] == 'Bound'
        and spec['volumeName'] == volume
        and spec['storageClassName'] == 'lab-' + kind + '-longhorn'
        and spec['accessModes'] == ['ReadWriteMany']
        and (not expected or volume == expected),
        'storage',
    )
    pv = get('pv', volume)
    link, ref = pv['spec'], pv['spec']['claimRef']
    check(
        not pv['metadata'].get('deletionTimestamp')
        and link['persistentVolumeReclaimPolicy'] == 'Retain'
        and link['csi']['driver'] == 'driver.longhorn.io'
        and link['csi']['volumeHandle'] == volume
        and (ref['name'], ref['namespace'], ref['uid']) == (claim, ns, meta['uid']),
        'storage',
    )
    if kind == 'exchange':
        check(
            link.get('storageClassName') == spec['storageClassName']
            and link.get('accessModes') == ['ReadWriteMany']
            and link.get('capacity', {}).get('storage') == '10Gi',
            'storage',
        )
    return volume


def home(job):
    name = 'home-' + job.owner.replace('-', '')
    declared = job.task['volume']
    if not declared:
        # An unconfigured user can graduate too. Never miss a disk still allocating.
        if get('pvc', name, job.ns, optional=True):
            retained(job.owner, name, 'home')
        return
    retained(job.owner, name, 'home', declared)


def binding_file(record):
    sid, generation = record['storage_id'], record['generation']
    check(STORAGE.fullmatch(sid) and type(generation) is int and generation > 0, 'storage')
    return STATE / 'volumes' / sid / str(generation) / 'binding.json'


def verify_record(job, record):
    check(
        record['nc_uid'] == mapped(job.sub)
        and record['coder_uuid'] == job.owner
        and record['posix_uid'] == job.task['uid']
        and type(record['posix_uid']) is int
        and 1000 <= record['posix_uid'] <= 2**31 - 2
        and STORAGE.fullmatch(record['storage_id'])
        and record['generation'] > 0,
        'identity',
    )
    anchor = record.get('retained_uid')
    if anchor:
        retained(job.owner, 'exchange-' + record['storage_id'], 'exchange', 'pvc-' + uid(anchor))


@dataclass(frozen=True)
class Experiment(Delivery):
    """The same immutable ownership is used from the PVC request to withdrawal."""

    cloud_user: str
    posix: int
    generation: int
    directory: Path

    @property
    def binding(self):
        return dict(
            storage_id=self.sid,
            coder_uuid=self.owner,
            nc_uid=self.cloud_user,
            posix_uid=self.posix,
            generation=self.generation,
            enabled=True,
        )

    @property
    def claim(self):
        return 'exchange-' + self.sid

    @property
    def publisher_names(self):
        return ('lab-exchange-dav-publisher', 'lab-exchange-publisher')

    def phase(self):
        metadata = namespace(self.owner)['metadata']
        expected = {
            'generation': str(self.generation),
            'uid': str(self.posix),
            'storage-id': self.sid,
            'claim': self.claim,
        }
        annotations = metadata['annotations']
        check(all(annotations.get(LAB + 'exchange-' + k) == v for k, v in expected.items()), 'storage')
        return annotations.get(LAB + 'exchange-phase')

    def volume(self):
        handle = retained(self.owner, self.claim, 'exchange')
        return handle[4:], handle

    def anchor(self, volume):
        return dict(
            binding=self.binding,
            namespace=self.ns,
            claim=self.claim,
            pvc_uid=uid(volume),
            volume_handle='pvc-' + volume,
        )

    def exchange(self, volume=None):
        return dict(
            storage_id=self.sid,
            claim=self.claim,
            posix_uid=self.posix,
            capacity_bytes=10 << 30,
            generation=self.generation,
            phase='ready' if volume else 'pending',
            pvc_uid=uid(volume) if volume else '',
            volume_handle='pvc-' + volume if volume else '',
        )


def attach(job, record):
    verify_record(job, record)
    check(record['enabled'] is True and record['phase'] in ('pending', 'ready'), 'storage')
    file = binding_file(record)
    disk = Experiment(
        job.owner,
        record['storage_id'],
        record['nc_uid'],
        record['posix_uid'],
        record['generation'],
        file.parent,
    )
    check(disk.ns == job.ns and namespace(job.owner)['metadata']['name'] == disk.ns, 'identity')
    pin(file, disk.binding)
    return disk


def projected(job, record):
    phase = record['phase']
    expected = {
        'phase': phase,
        'generation': str(record['generation']),
        'uid': str(job.task['uid']),
        'storage-id': record['storage_id'],
        'claim': 'exchange-' + record['storage_id'],
    }
    for _ in range(35):
        annotations = namespace(job.owner)['metadata']['annotations']
        if all(annotations.get(LAB + 'exchange-' + key) == value for key, value in expected.items()):
            return
        time.sleep(2)
    check(False, 'storage', retry=True)


def provision(job, record, vol, *, closing=False):
    """A pre-existing receipt always wins. Reauthorization cannot allocate
    a replacement, initialize again or silently accept a new PVC identity.
    """
    import student_bootstrap

    projected(job, record)
    job.report('renew')
    fixed = record.get('retained_uid')
    if not fixed:
        check(record['phase'] == 'pending', 'storage')
        fixed = student_bootstrap.prepare(job, vol, closing=closing)
        if not fixed:
            check(closing, 'storage')
            return record
    check(vol.volume() == (fixed, 'pvc-' + fixed), 'storage')
    pin(vol.directory / 'volume.json', vol.anchor(fixed))
    if closing:
        return dict(record, retained_uid=fixed)
    if record['phase'] == 'pending':
        job.report('renew')
        record = job.exchange('ready', generation=record['generation'], pvc_uid=fixed)
        projected(job, record)
    check(record['phase'] == 'ready' and record['pvc_uid'] == record['retained_uid'] == fixed, 'storage')
    return record


def grant(job, record, cloud_active):
    if not record or not record['enabled']:
        if record:
            verify_record(job, record)
            check(record['phase'] == 'revoked', 'storage')
            if not record.get('retained_uid'):
                check(not get('pvc', 'exchange-' + record['storage_id'], job.ns, optional=True), 'storage')
        job.report('renew')
        record = job.exchange('enable', generation=record['generation'] if record else 0)
    vol = attach(job, record)
    current = provision(job, record, vol)
    if cloud_active:
        import student_mounts

        student_mounts.publish(job, vol, current)
        job.observed.update(exchange=True, projects=job.settings['projects'])
    else:
        # A student may use Coder without ever opening Nextcloud. Include that
        # volume in the same daily set immediately, even after bootstrap detaches.
        import experiment_backup

        anchor = json.loads((vol.directory / 'volume.json').read_text())
        experiment_backup.policy(anchor, True, verified_detached=True, receipts=STATE.parent)


def withdraw(job, record, *, retiring=False):
    if not record:
        check(not job.observed['exchange'], 'storage')
        return
    verify_record(job, record)
    if record['enabled']:
        vol = attach(job, record)
        if record['phase'] == 'pending':
            record = provision(job, record, vol, closing=True)
        else:
            import student_mounts

            student_mounts.close(job, vol, record)
    if record['enabled'] or retiring:
        job.report('renew')
        record = job.exchange(
            'revoke', generation=record['generation'], pvc_uid=record.get('retained_uid', '')
        )
        projected(job, record)
    check(record['phase'] == 'revoked' and not record['enabled'], 'storage')
    verify_record(job, record)
    job.observed.update(exchange=False, projects=False)
