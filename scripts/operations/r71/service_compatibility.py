"""Compatibility checks for switching the account and training services.

The three initial training users are not the whole roster. Check aggregate
state in one read-only Policy transaction. No commands, names, IDs, personal
data or credentials are fetched. A rollback never drops a database migration.
"""

import json
from pathlib import Path

from policy_summary import read
from r71.versions import requires_empty_roster

# An active session and a UI page cannot establish that *every* managed home
# can run on an older controller. Include suspended owners and incomplete setup.
# Refuse an empty subjects table, just as the old directory check did.
NO_ENROLLMENTS = """
    SELECT to_json(EXISTS (SELECT FROM subjects)
                   AND NOT EXISTS (SELECT FROM student_enrollments));
"""

CATALOG = Path(__file__).resolve().parents[3] / 'services/lab-policy/internal/model/student_access.json'
SUMMARY = """
  SELECT json_build_object(
    'version', (SELECT max(version) FROM schema_migrations),
    'paired', EXISTS (SELECT FROM access_requests WHERE status='PENDING'
                      GROUP BY subject_id, pool_id HAVING count(*) > 1),
    'busy', EXISTS (SELECT FROM training_jobs WHERE finished_at IS NULL)
      OR EXISTS (SELECT FROM student_services WHERE leased_until > now()
                 OR stage IN ('queued','checking','retiring','retry')),
    'new_settings', EXISTS (SELECT FROM student_services
          WHERE COALESCE(settings->>'training','') <> ''
          OR (settings->>'projects'='true' AND settings->>'exchange'='false'))
      OR EXISTS (SELECT FROM access_requests WHERE gpu_scope='training')
      OR EXISTS (SELECT FROM grants WHERE gpu_scope='training')
  );
"""


# pg_get_expr text is used only to identify the two intended columns in
# the partial index. The migration tests assert its semantics on PostgreSQL.
PENDING_SCHEMA = """
    SELECT to_json((SELECT max(version) FROM schema_migrations) BETWEEN 42 AND 50 AND EXISTS (
        SELECT FROM pg_index i
        WHERE i.indrelid = 'access_requests'::regclass
        AND i.indexrelid = to_regclass('access_requests_one_pending')
        AND i.indisvalid AND i.indisunique AND i.indnkeyatts = 3
        AND pg_get_indexdef(i.indexrelid,1,true) = 'subject_id'
        AND pg_get_indexdef(i.indexrelid,2,true) = 'pool_id'
        AND pg_get_expr(i.indexprs,i.indrelid) LIKE '%gpu_scope%training%'
        AND pg_get_expr(i.indpred,i.indrelid) LIKE '%status%PENDING%'
    ));
"""


# Query the new columns only after confirming the migration. Older binaries
# ignore these fields, so a rollback would strand retries and mistake a
# repeated creation request for an unrelated account.
MEMBER_SCHEMA = """
    SELECT json_build_object(
        'valid', (SELECT max(version) FROM schema_migrations) BETWEEN 43 AND 50
            AND (SELECT count(*) = 3 FROM pg_attribute
                 WHERE attrelid='member_registrations'::regclass AND NOT attisdropped
                 AND ((attname = 'name_revision' AND atttypid='integer'::regtype AND attnotnull)
                      OR (attname IN ('initial_display_name','pending_display_name')
                          AND atttypid='text'::regtype AND NOT attnotnull)))
            AND (SELECT count(*) = 2 FROM pg_constraint
                 WHERE conrelid='member_registrations'::regclass AND contype='c' AND convalidated
                 AND conname IN ('member_name_revision_valid','member_name_change_valid')),
        'changed', EXISTS (SELECT FROM member_registrations
                           WHERE name_revision<>1 OR pending_display_name IS NOT NULL
                              OR btrim(display_name)='')
    );
"""


# 44 changes a view, 45 adds immutable references and 46–47 collect
# measurements. Each migration commits independently. Do not query a
# later relation while recovering from a partial upgrade.
EXPLICIT_SCHEMA = """
    SELECT to_json(position('s.tier' in pg_get_viewdef('student_training_permissions'::regclass))=0
        AND position('gpu_standard' in pg_get_viewdef('student_training_permissions'::regclass))>0);
"""

TEMPLATE_SCHEMA = """
    SELECT json_build_object(
        'valid', (SELECT count(*)=2 FROM pg_constraint
                  WHERE confrelid='resource_template_versions'::regclass AND contype='f'
                    AND confmatchtype='f' AND convalidated
                    AND conname IN ('registration_template_version','enrollment_template_version'))
            AND (SELECT count(*)=2 FROM pg_index WHERE indrelid='resource_template_versions'::regclass
                 AND indisvalid AND indisunique AND indpred IS NOT NULL)
            AND EXISTS (SELECT FROM pg_attribute WHERE attrelid='budgets'::regclass
                 AND attname='gpu_monthly_credits' AND attnotnull AND NOT attisdropped),
        'required', EXISTS (SELECT FROM member_registrations WHERE profile='custom')
            OR EXISTS (SELECT FROM student_enrollments WHERE profile='custom')
            OR EXISTS (SELECT FROM budgets WHERE gpu_monthly_credits<>60)
            OR EXISTS (SELECT FROM student_services p JOIN subjects s ON s.coder_user_id=p.owner_id
                  WHERE p.retirement='' AND ((p.settings->>'gpus' IN ('1','2')) IS DISTINCT FROM
                                              (s.tier IN ('gpu','advanced'))))
    );
"""

CREDIT_SCHEMA = """
    SELECT json_build_object(
        'valid', (SELECT count(*)=4 FROM schema_migrations WHERE version BETWEEN 43 AND 46)
            AND to_regclass('gpu_credit_spans') IS NOT NULL
            AND to_regclass('gpu_credit_allowances') IS NOT NULL
            AND to_regclass('gpu_credit_owner_month') IS NOT NULL,
        'open', EXISTS (SELECT FROM gpu_credit_runs WHERE closed_at IS NULL),
        'added', EXISTS (SELECT FROM gpu_credit_additions)
    );
"""


HISTORY_SCHEMA = """
    SELECT to_json((SELECT max(version) FROM schema_migrations) BETWEEN 47 AND 50
        AND EXISTS (SELECT FROM gpu_history_cursor WHERE singleton AND jsonb_typeof(checkpoint)='object')
        AND to_regclass('gpu_history_hours') IS NOT NULL
        AND to_regclass('gpu_history_usage') IS NOT NULL
        AND to_regclass('gpu_history_quiet') IS NOT NULL
        AND to_regclass('gpu_history_quiet_until') IS NOT NULL);
"""


BINDING_SCHEMA = """
    SELECT to_json((SELECT max(version) FROM schema_migrations) BETWEEN 48 AND 50
        AND to_regclass('training_bindings') IS NOT NULL
        AND to_regclass('account_training_permissions') IS NOT NULL
        AND EXISTS(SELECT FROM pg_attribute WHERE attrelid='training_jobs'::regclass
                   AND attname='retained_pin' AND attnotnull AND NOT attisdropped));
"""


GROUP_SCHEMA = """
    SELECT to_json((SELECT max(version) FROM schema_migrations) BETWEEN 49 AND 50
        AND to_regclass('training_allocations') IS NOT NULL
        AND EXISTS(SELECT FROM pg_attribute WHERE attrelid='training_jobs'::regclass
                   AND attname='pair_state' AND NOT attisdropped)
        AND EXISTS(SELECT FROM pg_attribute WHERE attrelid='gpu_credit_runs'::regclass
                   AND attname='node_count' AND attnotnull AND NOT attisdropped)
        AND EXISTS(SELECT FROM pg_attribute WHERE attrelid='gpu_credit_spans'::regclass
                   AND attname='node_rank' AND attnotnull AND NOT attisdropped));
"""


RESUME_SCHEMA = """
    SELECT to_json((SELECT max(version) FROM schema_migrations)=50
        AND EXISTS(SELECT FROM pg_attribute WHERE attrelid='training_jobs'::regclass
                   AND attname='snapshot_version' AND atttypid='smallint'::regtype AND attnotnull AND NOT attisdropped)
        AND EXISTS(SELECT FROM pg_attribute WHERE attrelid='training_jobs'::regclass
                   AND attname='resume_checkpoint' AND atttypid='jsonb'::regtype AND NOT attisdropped)
        AND EXISTS(SELECT FROM pg_constraint WHERE conrelid='training_jobs'::regclass
                   AND conname='training_resume_receipt' AND contype='c' AND convalidated));
"""


def verify_resources(k, version, *, legacy=False):
    if version not in (44, 45, 46, 47, 48, 49, 50) or read(k, EXPLICIT_SCHEMA) is not True:
        raise RuntimeError('unexpected explicit training access schema')
    if version >= 45:
        templates = read(k, TEMPLATE_SCHEMA)
        if templates['valid'] is not True:
            raise RuntimeError('invalid versioned resource template schema')
        if legacy and templates['required'] is not False:
            raise RuntimeError('keep the current API for assigned templates or explicit account settings')
    if version >= 46:
        credits = read(k, CREDIT_SCHEMA)
        if credits['valid'] is not True:
            raise RuntimeError('invalid GPU simulation schema')
        if legacy and (credits['open'] is not False or credits['added'] is not False):
            raise RuntimeError('keep the current API for GPU credit additions or pending runs')
    if version >= 47 and read(k, HISTORY_SCHEMA) is not True:
        raise RuntimeError('invalid GPU history schema')
    if version >= 48 and read(k, BINDING_SCHEMA) is not True:
        raise RuntimeError('invalid training binding schema')
    if version >= 49 and read(k, GROUP_SCHEMA) is not True:
        raise RuntimeError('invalid distributed training schema')
    if version >= 50 and read(k, RESUME_SCHEMA) is not True:
        raise RuntimeError('invalid training checkpoint schema')
    print('PASS explicit resource schema', version)


def verify_member_schema(k):
    data = read(k, MEMBER_SCHEMA)
    if data['valid'] is not True or type(data['changed']) is not bool:
        raise RuntimeError('invalid member name schema')
    print('PASS recoverable member name schema')
    return data['changed']


def verify_member_rows(items):
    for item in items:
        version = item.get('name_revision')
        if item['stage'] == 'incomplete':
            if version is not None or 'pending_display_name' in item:
                raise RuntimeError('incomplete member cannot be renamed')
        elif type(version) is not int or version < 1:
            raise RuntimeError('missing member name revision')


def verify_requests(k):
    if read(k, PENDING_SCHEMA) is not True:
        raise RuntimeError('independent application index or version missing')
    print('PASS independent workspace and training application schema')


def verify_directory(services):
    if services.get('catalog') != json.loads(CATALOG.read_bytes()):
        raise RuntimeError('unexpected student GPU choices')
    for account in services['students']:
        activity = account['activity']
        if not all(isinstance(activity[key], bool) for key in ('workspace', 'gpu_held')):
            raise RuntimeError('unexpected student activity')
        if any(activity.values()) is not account['busy']:
            raise RuntimeError('busy student reported as idle')


def check_move(k, before, after):
    if (before.controller, before.api) == (after.controller, after.api):
        return  # Only a flag changed.
    if requires_empty_roster(before, after) and read(k, NO_ENROLLMENTS) is not True:
        raise RuntimeError('keep the enrolled CPU accounts managed')
    if not (before.project_volumes or after.project_volumes):
        return  # Older rollback paths have their own pre-migration schema.
    status = read(k, SUMMARY)
    # 40 is possible after a failed migration. A retry applies 41 and
    # revalidates the API. The previous version also works with empty additions.
    # The new index can remain when rolling back, but earlier APIs cannot
    # distinguish simultaneous pending decisions for the same learner/pool.
    if before.independent_requests and after.independent_requests:
        # Both builds require the deployed index. Don't wait for a failed
        # restart to find a missing migration or an unusable unique index.
        verify_requests(k)
        minimum = 42
    elif before.independent_requests or after.independent_requests:
        minimum = 41
    else:
        minimum = 39
    if status['version'] not in range(minimum, 51):
        raise RuntimeError('unexpected Policy schema for this transition')
    if before.resource_templates and after.resource_templates and status['version'] < 46:
        raise RuntimeError('expected complete resource template and simulation schema')
    if before.gpu_history and after.gpu_history and status['version'] < 47:
        raise RuntimeError('expected complete GPU history schema')
    if after.resume_training and not after.resume_controller:
        raise RuntimeError('install checkpoint controller before resume API')
    # Rolling back a failed first migration may still encounter schema 49.
    # In either direction, pending training must drain (see the busy check).
    if before.resume_training and after.resume_training and status['version'] < 50:
        raise RuntimeError('missing training checkpoint schema')
    if after.group_training and not after.group_controller:
        raise RuntimeError('install distributed controller before training API')
    if before.group_training and status['version'] < 49:
        raise RuntimeError('missing distributed training schema')
    if before.group_training and not after.group_training and read(k, """
        SELECT to_json(NOT EXISTS (SELECT FROM training_jobs WHERE spec->>'node_count'='2')
           AND NOT EXISTS (SELECT FROM gpu_credit_runs WHERE node_count=2));
    """) is not True:
        raise RuntimeError('distributed records require a group-aware API')
    if after.account_training and status['version'] < 48:
        raise RuntimeError('install verified training bindings before switching Policy')
    if before.account_training and not after.account_training and read(k, """
        SELECT to_json(EXISTS (SELECT FROM training_bindings WHERE origin='pilot' AND revision<>1));
    """):
        raise RuntimeError('rollback would restore old training rights after an operator edit')
    if status['version'] >= 44:
        verify_resources(k, status['version'], legacy=not after.resource_templates)
    if status['version'] >= 43:
        if verify_member_schema(k) and not after.member_names:
            raise RuntimeError('keep the current API for corrected, pending or missing member names')
    elif before.member_names and after.member_names:
        raise RuntimeError('expected member name schema')
    if status['version'] >= 42 and not after.independent_requests and status['paired'] is not False:
        raise RuntimeError('keep the current API until paired pending requests have separate decisions')
    if status['busy'] is not False:
        raise RuntimeError('finish pending training and student operations before release')
    downgrade = (
        before.per_task_training
        and not after.per_task_training
        or (before.project_volumes and not after.project_volumes)
    )
    if downgrade:
        if status['new_settings'] is not False or (
            status['version'] >= 41
            and read(k, 'SELECT to_json(EXISTS(SELECT FROM student_project_views));') is not False
        ):
            raise RuntimeError('keep current services for independent projects or training approvals')
    print('PASS aggregate account and training check at schema', status['version'])
