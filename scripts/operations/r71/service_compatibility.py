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
    SELECT to_json((SELECT max(version) FROM schema_migrations) IN (42,43) AND EXISTS (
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
        'valid', (SELECT max(version) FROM schema_migrations) = 43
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
        compatible = (42, 43)
    elif before.independent_requests or after.independent_requests:
        compatible = (41, 42, 43)
    else:
        compatible = (39, 40, 41, 42, 43)
    if status['version'] not in compatible:
        raise RuntimeError('unexpected Policy schema for this transition')
    if status['version'] == 43:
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
