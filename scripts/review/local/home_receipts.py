"""Run the operator's real aggregate query against the HTTP suite's disposable schema."""

import json
from pathlib import Path
import subprocess

QUERY = Path(__file__).resolve().parents[2] / 'operations/lab_health/home_receipts.sql'


def exercise_receipts(db):
    # Temporary relations inherit column types from migrations. No mutation of
    # the service's fixtures and no dependency on their number or identifiers.
    setup = """
        BEGIN;
        CREATE TEMP TABLE homes AS SELECT * FROM public.homes WITH NO DATA;
        CREATE TEMP TABLE home_storage_locations AS SELECT * FROM public.home_storage_locations WITH NO DATA;
        CREATE TEMP TABLE home_backup_settings AS SELECT * FROM public.home_backup_settings WITH NO DATA;
        CREATE TEMP TABLE home_backup_scheduled AS SELECT * FROM public.home_backup_scheduled WITH NO DATA;
        CREATE TEMP TABLE home_identities AS SELECT * FROM public.home_identities WITH NO DATA;
        CREATE TEMP TABLE ssd_identities AS SELECT * FROM public.ssd_identities WITH NO DATA;
        CREATE TEMP TABLE exchange_bindings AS SELECT * FROM public.exchange_bindings WITH NO DATA;
        CREATE TEMP TABLE student_exchange_volumes AS SELECT * FROM public.student_exchange_volumes WITH NO DATA;
        CREATE TEMP TABLE storage_tasks AS SELECT * FROM public.storage_tasks WITH NO DATA;
        SET LOCAL search_path = pg_temp, pg_catalog;

        INSERT INTO homes (coder_user_id, status, backend_kind, init_pvc_uid, volume_name, initialized_at)
        SELECT md5(i::text)::uuid,
               CASE WHEN i = 14 THEN 'SUSPENDED' ELSE 'READY' END,
               CASE WHEN i = 15 THEN 'other' ELSE 'longhorn' END, 'claim-' || i, 'volume-' || i,
               now() - CASE WHEN i = 7 THEN interval '2 min' ELSE interval '8 days' END
        FROM generate_series(1, 15) AS n(i);

        INSERT INTO home_backup_settings (owner_id, enabled, frequency)
        SELECT md5(i::text)::uuid, true, CASE WHEN i = 13 THEN 'manual' ELSE 'weekly' END
        FROM generate_series(11, 13) AS n(i);

        INSERT INTO home_backup_scheduled (owner_id, pvc_uid, volume, state, job_name,
                                            observed_at, last_success_at)
        SELECT md5(i::text)::uuid, 'claim-' || CASE WHEN i = 4 THEN 1 ELSE i END,
               'volume-' || CASE WHEN i = 5 THEN 1 ELSE i END,
               CASE i WHEN 8 THEN 'failed' WHEN 9 THEN 'unknown' ELSE 'success' END,
               CASE WHEN i = 11 THEN 'lab-home-' || md5(i::text) ELSE 'coder-home-daily' END,
               now() - CASE i WHEN 2 THEN interval '16 min' WHEN 3 THEN interval '-1 min'
                              ELSE interval '3 min' END,
               now() - CASE WHEN i IN (10, 11) THEN interval '31 hours' ELSE interval '8 hours' END
        FROM generate_series(1, 13) AS n(i) WHERE i NOT IN (6, 7);
        INSERT INTO home_storage_locations(owner_id,volume_name,kind,nodes,observed_at)
        SELECT md5(i::text)::uuid, 'volume-' || CASE WHEN i=4 THEN 1 ELSE i END,
            CASE WHEN i=5 THEN 'nfs' ELSE 'longhorn' END,
            CASE i WHEN 8 THEN '[{"name":"node","disk_path":"/wrong"}]'::jsonb
                   WHEN 9 THEN '[]'::jsonb WHEN 10 THEN '{}'::jsonb
                   WHEN 12 THEN jsonb_build_array(node,node)
                   ELSE jsonb_build_array(node) END,
            now() - CASE i WHEN 2 THEN interval '121 sec' WHEN 3 THEN interval '-1 min'
                           WHEN 13 THEN interval '120 sec' ELSE interval '1 min' END
        FROM generate_series(1,15) AS n(i)
        CROSS JOIN (SELECT jsonb_build_object('name','node','disk_path','/data/longhorn') AS node) a
        WHERE i NOT IN (6,7);

        -- A home can be healthy even if a separate backup failed or is late.
        UPDATE homes SET initialized=true, uid=10001+n, gid=20001+n,
            namespace='coder-u-' || coder_user_id::text, claim='home-' || md5(n::text),
            hard_limit_bytes=10737418240, provision_task_id=md5('task-' || n)::uuid
        FROM generate_series(1,13) AS g(n) WHERE coder_user_id=md5(n::text)::uuid;
        UPDATE homes SET init_uid=uid, init_gid=gid;
        INSERT INTO home_identities (owner_id,uid,gid)
        SELECT coder_user_id,uid,gid FROM homes WHERE initialized;
        INSERT INTO storage_tasks (task_id,coder_user_id,status,namespace,quota_bytes,receipt)
        SELECT provision_task_id,coder_user_id,status,namespace,hard_limit_bytes,
            jsonb_build_object(
                'task_id', provision_task_id, 'coder_user_id', coder_user_id, 'status', status,
                'claim', claim, 'namespace', namespace, 'volume', volume_name, 'extra', true,
                'uid', uid, 'gid', gid, 'hard_limit_bytes', hard_limit_bytes,
                'longhorn', jsonb_build_object(
                    'pvc_uid', init_pvc_uid, 'pv_name', volume_name,
                    'capacity_bytes', hard_limit_bytes, 'bound', true
                )
            )
        FROM homes WHERE initialized;
        -- An old NFS home remains eligible without a Longhorn receipt.
        INSERT INTO homes (coder_user_id,status,backend_kind,uid,gid)
        VALUES (md5('nfs')::uuid,'READY','nfs',30000,30000);
        INSERT INTO exchange_bindings (coder_user_id,posix_uid,storage_id,phase,pvc_uid,volume_handle)
        SELECT md5(n::text)::uuid,10001+n,md5('disk-' || n),'ready',md5('exchange-'||n)::uuid::text,
            'pvc-' || md5('exchange-'||n)::uuid::text FROM generate_series(1,7) AS g(n);
        INSERT INTO student_exchange_volumes (storage_id,pvc_uid,volume_handle)
        SELECT storage_id,pvc_uid::uuid,volume_handle FROM exchange_bindings
            WHERE storage_id IN (md5('disk-1'),md5('disk-2'),md5('disk-4'));
        UPDATE exchange_bindings SET phase='pending',pvc_uid='',volume_handle=''
            WHERE storage_id=md5('disk-1');
    """
    faults = """
        -- A different owner's GID appears as a UID in another backend. An
        -- SSD-only owner, an exchange-only owner and a legacy home all count.
        INSERT INTO ssd_identities (owner_id,uid,gid) VALUES
            (md5('ssd')::uuid,20002,30001), (md5('2')::uuid,40000,20003);
        INSERT INTO exchange_bindings (coder_user_id,posix_uid) VALUES
            (md5('invalid')::uuid,65534), (md5('edge')::uuid,2147483647),
            (md5('low')::uuid,9999), (md5('nfs-conflict')::uuid,30000);
        UPDATE homes SET init_pvc_uid='claim-3' WHERE coder_user_id=md5('4')::uuid;
        UPDATE homes SET volume_name='volume-5' WHERE coder_user_id=md5('6')::uuid;
        DELETE FROM home_identities WHERE owner_id=md5('7')::uuid;
        UPDATE homes SET initialized=false WHERE coder_user_id=md5('8')::uuid;
        UPDATE storage_tasks SET receipt=NULL WHERE coder_user_id=md5('9')::uuid;
        UPDATE storage_tasks SET receipt=jsonb_set(receipt,'{longhorn,pvc_uid}','"wrong"')
            WHERE coder_user_id=md5('10')::uuid;
        UPDATE storage_tasks SET coder_user_id=md5('1')::uuid WHERE coder_user_id=md5('11')::uuid;
        UPDATE homes SET init_gid=90000 WHERE coder_user_id=md5('12')::uuid;
    """
    disk_faults = """
        -- A pending owner's retained PVC is still reserved. The next owner
        -- claims it. A third owner's active disk differs from its own receipt.
        UPDATE exchange_bindings SET pvc_uid=md5('exchange-1')::uuid::text,
            volume_handle='pvc-' || md5('exchange-1')::uuid::text WHERE storage_id=md5('disk-3');
        UPDATE exchange_bindings SET pvc_uid=md5('different')::uuid::text,
            volume_handle='pvc-' || md5('different')::uuid::text WHERE storage_id=md5('disk-4');
        UPDATE exchange_bindings SET volume_handle='wrong' WHERE storage_id=md5('disk-5');
        UPDATE exchange_bindings SET volume_handle='volume-6' WHERE storage_id=md5('disk-6');
        UPDATE exchange_bindings SET pvc_uid='',volume_handle='' WHERE storage_id=md5('disk-7');
    """
    query = QUERY.read_text()
    result = subprocess.run(
        ['psql', '-XqAt', db['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1'],
        input=(setup + query + 'SAVEPOINT original;' + faults + query
               + 'ROLLBACK TO original;' + disk_faults + query + '\nROLLBACK;\n'),
        text=True,
        stdout=subprocess.PIPE,
        env=db,
        check=True,
        timeout=10,
    )
    base, changed, exchanged = map(json.loads, result.stdout.splitlines())
    if base['locations'] != dict(total=13, current=3, initial=1, missing=3, stale=1, invalid=5):
        raise AssertionError('location freshness, structure or current binding differs')
    print('PASS current Longhorn locations, separate from backup and usage timestamps')
    counts = base['receipts']
    # One current platform schedule, one weekly and one enabled/manual.
    # Missing = retired claim, retired PV, absent, wrong job for weekly.
    if counts != dict(total=13, current=3, stale=2, missing=4, initial=1, failed=1, pending=1, late=1):
        raise AssertionError(f'unexpected receipt summary {counts!r}')
    good = dict(total=14, ok=14, invalid=0, shared=0, reused=0, changed=0, unconfirmed=0)
    bad = dict(total=19, ok=1, invalid=3, shared=4, reused=4, changed=1, unconfirmed=6)
    mixed = dict(total=14, ok=8, invalid=0, shared=0, reused=3, changed=0, unconfirmed=3)
    if base['bindings'] != good or changed['bindings'] != bad or exchanged['bindings'] != mixed:
        raise AssertionError('home binding counts do not match the seeded faults')
    print('PASS distinct and retained exchange volumes, Home ownership and current provisioning receipts')
    print('PASS separate Home receipt health, current bindings and personal schedules')
