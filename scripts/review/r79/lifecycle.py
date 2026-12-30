"""Disposable Keycloak, Coder, Policy and PostgreSQL. No connection to a cluster."""

import json
import os
from pathlib import Path
import secrets
import signal
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'r77'))
from integration import PREFIX, call, free_url, login, policy, postgres, services, sign_in, sql, stop_trial
from local.openapi import validate
from local.student_delivery import check_delivery, linked_cases, graduated_cases


def run():
    internal, access = free_url(), secrets.token_hex(32)
    with services() as (work, issuer, api, coder, token, _), postgres() as db:
        login.configure(api, login.before(api))
        with policy(work, db, issuer, api, coder, token, student_sync=(internal, access)) as public:

            def roster():
                data = call(public, 'GET', PREFIX + '/admin/members', token=token)
                assert not any(
                    word in json.dumps(data) for word in ('email', 'password', 'idp_id', 'lease', 'pvc_uid')
                )
                return validate('members', 'MemberDirectory', data)['services']

            def create(role, name, status, **fields):
                choice = 'custom' if 'template' in fields else ('research' if role == 'student' else 'none')
                request = dict(
                    request_id=str(uuid.uuid4()),
                    role=role,
                    username=name,
                    display_name='',
                    profile=choice,
                    password=secrets.token_hex(14),
                    **fields,
                )
                result = call(
                    public, 'POST', PREFIX + '/admin/members', request, token=token, expect=(status,)
                )
                if status == 201:
                    validate('members', 'CreateMember', request)
                    validate('members', 'CreatedMember', result)
                    repeat = call(public, 'POST', PREFIX + '/admin/members', request, token=token)
                    assert validate('members', 'CreatedMember', repeat)['replayed']
                return request, result

            def operate(action, status=200, **fields):
                return call(
                    internal,
                    'POST',
                    '/internal/v1/student-services/' + action,
                    fields,
                    bearer=access,
                    expect=(status,),
                )

            def edit(status, action, record=None, key=None, **values):
                row = record or roster()['students'][0]
                body = dict(action=action, username=row['username'], revision=row['revision'], **values)
                result = call(
                    public,
                    'POST',
                    PREFIX + '/admin/student-services/' + row['id'],
                    body,
                    token=token,
                    idempotency=key or str(uuid.uuid4()),
                    expect=(status,),
                )

                if status == 202:
                    validate('members', 'StudentChange', body)
                    validate('members', 'StudentChangeAccepted', result)
                return result

            catalog = json.loads(
                (
                    Path(__file__).resolve().parents[3]
                    / 'services/lab-policy/internal/model/student_access.json'
                ).read_bytes()
            )
            assert roster() == dict(students=[], advisors_available=True, advisors=[], catalog=catalog)
            teacher, _ = create('teacher', 'office-79', 201)
            (advisor,) = roster()['advisors']
            assert advisor['username'] == teacher['username'] and len(advisor['key']) == 64
            options = dict(gpus=2, exchange=True, projects=True, advisors=[advisor['key']])
            for bad in (
                dict(gpus=3),
                dict(training='single'),
                dict(gpus=0, training='invalid'),
                dict(gpus=-1),
                dict(advisors=['0' * 64]),
                dict(advisors=[advisor['key']] * 2),
            ):
                create('student', 'no-account', 400, services=dict(options, **bad))
            create('teacher', 'teacher-invalid', 400, services=options)
            # A real first login can occur long after the selected template
            # has changed. Preserve the original limits and any later GPU edit.
            template = dict(id=str(uuid.uuid4()), revision=1)
            path = PREFIX + '/admin/resource-templates/' + template['id']
            spec = dict(name='实验组', cores=6, memory_gib=24, workspaces=3, home_gib=70,
                        gpus=2, training='', monthly_credits=37)
            def save(revision, values):
                saved = call(public, 'PUT', path, dict(expected_revision=revision, spec=values), token=token)
                assert saved == dict(template, revision=revision + 1, **values)
            save(0, spec)
            member, created = create('student', 'learner-79', 201, services=options, template=template)
            save(1, dict(spec, cores=8, monthly_credits=90))
            call(public, 'POST', path + '/archive', dict(expected_revision=2), token=token)
            repeat = call(public, 'POST', PREFIX + '/admin/members', member, token=token)
            assert repeat['replayed'] and repeat['template'] == template
            assert created['services'] == options and created['stage'] == 'waiting'
            print('PASS live directory selection, invalid options, advisor binding and creation replay')
            (account,) = roster()['students']
            task = operate('claim', id=account['id'])['task']
            assert 'coder_user_id' not in task and task['settings'] == options
            lease = {k: task[k] for k in ('id', 'revision', 'lease')}
            edit(409, 'save', settings=options)
            operate('report', stage='cloud', **lease)
            check_delivery(db, 'waiting')
            check_delivery(
                db,
                'waiting',
                "UPDATE student_services SET stage='portal', next_check=now()-interval '1 day';",
            )
            key = str(uuid.uuid4())
            next_options = dict(options, gpus=1)
            for _ in range(2):
                assert edit(202, 'save', account, key, settings=next_options)['accepted']
            edit(409, 'save', account, settings=options)
            operate('report', 409, stage='ready', **lease)
            before = roster()['students'][0]
            assert before['revision'] == account['revision'] + 1
            assert sql(db, 'SELECT count(*) FROM storage_tasks') == '0'
            sign_in(
                issuer,
                coder,
                public,
                [
                    dict(
                        name=member['username'],
                        initial=member['password'],
                        role='student',
                        display='',
                        fullName='@' + member['username'] + ' 同学',
                        profile=member['profile'],
                    )
                ],
            )
            (row,) = roster()['students']
            assert row['revision'] > before['revision'] and row['settings'] == next_options
            assert row['coder_user_id'] and sql(db, 'SELECT count(*) FROM storage_tasks') == '1'
            check = sql(
                db,
                """SELECT gpu_standard,gpu_premium,cpu_millicores,memory_bytes,max_workspaces,
                          home_bytes,gpu_monthly_credits
                     FROM subjects JOIN budgets USING(coder_user_id) WHERE username='learner-79'""",
            )
            assert check == f'1|0|6000|{24 << 30}|3|{70 << 30}|37', check
            print('PASS archived template snapshot and explicit GPU override without changing member labels')
            linked_cases(db)
            detail = call(public, 'GET', PREFIX + '/admin/users/' + row['coder_user_id'], token=token)
            assert validate('public', 'AdminUser', detail)['gpu_access_managed'] is True
            print(
                'PASS first sign-in, prior edit, single compute enrollment, direct GPU quota and stale lease denial'
            )
            edit(400, 'graduate', confirm='other')
            for mode in ('single', 'approval'):
                updated = dict(next_options, gpus=0, training=mode)
                edit(202, 'save', settings=updated)
                row = roster()['students'][0]
                assert (
                    row['settings'] == updated
                    and sql(
                        db,
                        "SELECT gpu_standard FROM budgets JOIN subjects USING(coder_user_id) WHERE username='learner-79'",
                    )
                    == '0'
                )
            edit(202, 'save', settings=next_options)
            row = roster()['students'][0]
            assert row['settings'] == next_options
            print('PASS edit training-only settings and restore shared GPU permission')
            assert row['storage_busy']
            edit(409, 'graduate', confirm=row['username'])
            sql(db, "UPDATE storage_tasks SET status='READY'")
            edit(202, 'graduate', confirm=row['username'])
            job = operate('claim', id=row['id'])['task']
            values = {k: job[k] for k in ('id', 'revision', 'lease')}
            operate('report', stage='blocked', issue='running', **values)
            check_delivery(db, 'blocked')
            assert not roster()['students'][0].get('retirement')
            assert sql(db, "SELECT status FROM subjects WHERE username='learner-79'") == 'active'
            edit(202, 'graduate', confirm=row['username'])
            job = operate('claim', id=row['id'])['task']
            values = {k: job[k] for k in ('id', 'revision', 'lease')}
            operate('report', stage='blocked', issue='papers_returned', **values)
            student = roster()['students'][0]
            assert student['issue'] == 'papers_returned' and not student.get('retirement')
            assert sql(db, "SELECT status FROM subjects WHERE username='learner-79'") == 'active'
            edit(202, 'graduate', confirm=row['username'])
            for stage in ('retiring', 'graduated'):
                job = operate('claim', id=row['id'])['task']
                values = {k: job[k] for k in ('id', 'revision', 'lease')}
                if stage == 'retiring':
                    operate('report', 409, stage=stage, idle=True, **values)
                    operate('report', stage=stage, idle=True, papers_clear=True, **values)
                else:
                    operate('report', 409, stage=stage, idle=True, **values)
                    operate(
                        'report',
                        stage=stage,
                        idle=True,
                        mounts_closed=True,
                        identity_closed=True,
                        data_retained=True,
                        papers_clear=True,
                        **values,
                    )
            assert roster()['students'][0]['retirement'] == 'graduated'
            graduated_cases(db)
            # The identity fixture is intentionally still enabled in Keycloak.
            # The registration must independently block post-graduation writes.
            result = call(
                public, 'POST', PREFIX + '/admin/members/' + member['request_id'] + '/display-name',
                dict(username=member['username'], name_revision=1, display_name='王琪'),
                token=token, expect=(409,),
            )
            assert result['details']['reason'] == 'changed'
            edit(409, 'save', settings=options)
            assert sql(db, "SELECT status FROM subjects WHERE username='learner-79'") == 'suspended'
            assert (
                sql(
                    db,
                    "SELECT count(*) FROM homes JOIN subjects USING(coder_user_id) WHERE username='learner-79'",
                )
                == '1'
            )
            print(
                'PASS graduation cancellation while busy, reconfirmation, mandatory receipts and retained Home'
            )


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, stop_trial)
    os.umask(0o077)
    run()
