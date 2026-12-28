"""Check student delivery on the disposable account suite's real schema.

Each case starts with exactly one portal-managed student. Changes that model
broken external receipts are rolled back before the next API call.
"""

import json
from pathlib import Path
import subprocess

from .policy_rollout import check_enrollment

QUERY = (Path(__file__).resolve().parents[2] / 'operations/lab_health/student_delivery.sql').read_text()


def check_delivery(db, outcome, setup=''):
    result = subprocess.run(
        ['psql', '-qXAt', db['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1'],
        input='BEGIN;\n' + setup + '\n' + QUERY + '\nROLLBACK;\n',
        env=db,
        check=True,
        timeout=10,
        text=True,
        stdout=subprocess.PIPE,
    )
    counts = json.loads(result.stdout)
    assert counts['total'] == counts[outcome] == 1 and sum(counts.values()) == 2, (outcome, counts)


def linked_cases(db):
    check_enrollment(db, enrolled=True)
    check_delivery(db, 'working')
    check_delivery(db, 'inconsistent', 'DELETE FROM student_services;')
    for stage, result in [('teacher', 'waiting'), ('retry', 'retry'), ('disk', 'working')]:
        check_delivery(db, result, f"UPDATE student_services SET stage='{stage}';")
    overdue = "UPDATE student_services SET next_check=now()-interval '20 minutes';"
    check_delivery(db, 'overdue', overdue)
    check_delivery(
        db,
        'working',
        overdue
        + """
        UPDATE student_services SET lease=gen_random_uuid(),leased_until=now()+interval '4 minutes';
    """,
    )
    check_delivery(
        db,
        'disk_failed',
        """
        UPDATE student_services SET stage='disk';
        UPDATE homes SET status='FAILED' WHERE coder_user_id IN (SELECT owner_id FROM student_services);
    """,
    )
    ready = """
        UPDATE homes SET status='READY',initialized=true,volume_name='pvc-'||gen_random_uuid()::text
            WHERE coder_user_id IN (SELECT owner_id FROM student_services);
        UPDATE student_services SET stage='ready',observed=(settings-'gpus')||'{"training":true}';
    """
    exchange = """
        INSERT INTO exchange_bindings(storage_id,issuer,subject,coder_user_id,nc_uid,posix_uid,claim,
                    namespace,identity_active,group_present,enabled,generation,phase,capacity_bytes,
                    pvc_uid,volume_handle)
        SELECT repeat('a',32),'local','local',owner_id,'local',320010,'exchange-'||repeat('a',32),
               'coder-u-'||owner_id,true,true,true,1,'ready',10737418240,'trial','trial'
        FROM student_services;
    """
    check_delivery(db, 'inconsistent', ready)
    check_delivery(db, 'ready', ready + exchange)
    check_delivery(
        db, 'inconsistent', ready + exchange + "UPDATE student_services SET observed=observed-'advisors';"
    )
    check_delivery(db, 'inconsistent', ready + exchange + 'UPDATE budgets SET gpu_standard=2;')
    check_delivery(db, 'inconsistent', ready + exchange + 'DELETE FROM student_enrollments;')
    project = (
        ready
        + """
        UPDATE student_services SET settings=settings||'{"exchange":false}',observed=observed||'{"exchange":false}';
        INSERT INTO student_project_views(student_id,owner_id,view_id,volume_name,posix_uid)
        SELECT p.id,p.owner_id,repeat('b',32),h.volume_name,h.uid
        FROM student_services p JOIN homes h ON h.coder_user_id=p.owner_id;
    """
    )
    check_delivery(db, 'ready', project)
    check_delivery(db, 'inconsistent', project + 'UPDATE student_project_views SET posix_uid=posix_uid+1;')
    check_delivery(db, 'inconsistent', project + 'DELETE FROM student_project_views;')
    single = (
        project
        + """
        UPDATE student_services SET settings=settings||'{"gpus":0,"training":"single"}';
        UPDATE budgets SET gpu_standard=0;
        UPDATE subjects SET tier='basic' WHERE coder_user_id IN (SELECT owner_id FROM student_services);
    """
    )
    check_delivery(db, 'ready', single)
    check_delivery(db, 'paused', single + "UPDATE subjects SET status='suspended';")
    print('PASS queue, leases, receipt drift, GPU, project-only and combined views')


def graduated_cases(db):
    check_enrollment(db, enrolled=True)
    check_delivery(db, 'graduated')
    check_delivery(db, 'not_closed', "UPDATE subjects SET status='active';")
    request = """
        INSERT INTO access_requests(id,subject_id,status,pool_id,cpu_millicores,memory_bytes,
                                    gpu_standard,gpu_premium,duration_seconds)
        SELECT gen_random_uuid(),owner_id,'PENDING','gpu-standard',1000,2147483648,1,0,600 FROM student_services;
    """
    check_delivery(db, 'not_closed', request)
    check_delivery(db, 'not_closed', '''
        INSERT INTO student_project_views(student_id,owner_id,view_id,volume_name,posix_uid)
        SELECT id,owner_id,repeat('d',32),'pvc-'||gen_random_uuid()::text,350000 FROM student_services;
    ''')
    granted = (
        request
        + """
        UPDATE access_requests SET status='APPROVED';
        INSERT INTO grants(id,subject_id,request_id,pool_id,max_cpu,max_memory,max_gpu_standard,
                           max_gpu_premium,max_uses,max_concurrent,valid_from,valid_until,created_by)
        SELECT gen_random_uuid(),subject_id,id,pool_id,1000,2147483648,1,0,1,1,now(),now()+interval '5 minutes',
               gen_random_uuid() FROM access_requests;
    """
    )
    check_delivery(db, 'not_closed', granted)
    check_delivery(db, 'graduated', granted + 'UPDATE grants SET revoked_at=now();')
    print('PASS retained Home, closed identity, no outstanding approvals or grants')
