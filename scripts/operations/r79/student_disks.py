"""Retained student volumes. No delete or replace operations on volumes or files."""

import json
import os
import sys
import time

from student_control import LAB, STATE, STORAGE, check, get, uid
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


def pin(file, data):
    file.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    check(
        not file.parent.is_symlink()
        and file.parent.stat().st_uid == os.getuid()
        and not file.parent.stat().st_mode & 0o077,
        'storage',
    )
    if not file.exists():
        with file.open('x') as out:
            json.dump(data, out)
            out.flush()
            os.fsync(out.fileno())
    check(
        not file.is_symlink()
        and file.stat().st_uid == os.getuid()
        and json.loads(file.read_text()) == data,
        'storage',
    )


def verify_record(job, record):
    check(
        record['nc_uid'] == mapped(job.sub)
        and record['coder_uuid'] == job.owner
        and record['posix_uid'] == job.task['uid']
        and record['posix_uid'] >= 1000
        and STORAGE.fullmatch(record['storage_id'])
        and record['generation'] > 0,
        'identity',
    )
    anchor = record.get('retained_uid')
    if anchor:
        retained(job.owner, 'exchange-' + record['storage_id'], 'exchange', 'pvc-' + uid(anchor))


def attach(job, record):
    """Bind the existing R50 helpers once in a short-lived worker process.
    No password-based student login or interactive admin session is involved.
    """
    import exchange_gate as gate
    import exchange_pilot as pilot

    check('exchange_volume' not in sys.modules and gate.selected_student is None)
    verify_record(job, record)
    check(record['enabled'] and record['phase'] in ('pending', 'ready'), 'storage')
    binding = {
        key: record[key]
        for key in ('storage_id', 'coder_uuid', 'nc_uid', 'posix_uid', 'generation', 'enabled')
    }
    file = binding_file(record)
    pin(file, binding)
    gate.selected_student = dict(
        username=job.user,
        idp_user_id=job.sub,
        posix=record['posix_uid'],
        coder_user_id=job.owner,
        exchange_generation=record['generation'],
    )
    pilot.path, pilot.directory = file, file.parent
    import exchange_volume as vol

    check(vol.ns == job.ns and vol.b == binding and vol.a == gate.selected_student, 'storage')
    return vol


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
    import exchange_ready as ready

    projected(job, record)
    job.report('renew')
    fixed = record.get('retained_uid')
    if fixed:
        check(vol.volume() == (fixed, 'pvc-' + fixed), 'storage')
    else:
        check(record['phase'] == 'pending', 'storage')
        # Admission pins the bootstrap generation, owner, claim, and binder.
        # Reuse a pending claim only inside the same verified generation.
        existing = get('pvc', vol.claim, vol.ns, optional=True)
        if existing:
            meta = existing['metadata']
            check(
                meta['annotations'][LAB + 'generation'] == str(record['generation'])
                and meta['labels'][LAB + 'owner-id'] == job.owner,
                'storage',
            )
        elif closing:
            return record
        else:
            check(not (vol.path.parent / 'volume.json').exists(), 'storage')
        vol.provision()
        if not (vol.path.parent / 'verified.json').exists():
            import exchange_init

            job.report('renew')
            exchange_init.run([])
        _, receipt = ready.evidence()
        fixed = receipt['pvc_uid']
    check(vol.volume() == (fixed, 'pvc-' + fixed), 'storage')
    anchor = dict(
        binding=vol.b, namespace=vol.ns, claim=vol.claim, pvc_uid=fixed, volume_handle='pvc-' + fixed
    )
    pin(vol.path.parent / 'volume.json', anchor)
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
        import exchange_daily

        anchor = json.loads((vol.path.parent / 'volume.json').read_text())
        exchange_daily.policy(anchor, True, verified_detached=True, receipts=STATE.parent)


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
