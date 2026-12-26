"""Compatibility checks for switching the account and training services.

The three initial training users are not the whole roster. Check aggregate
state in one read-only Policy transaction. No commands, names, IDs, personal
data or credentials are fetched. A rollback never drops a database migration.
"""

import json
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[3] / 'services/lab-policy/internal/model/student_access.json'
READ = (
    '-n',
    'lab-candidate-r8',
    'exec',
    'postgres-0',
    '--',
    'psql',
    '-qXAt',
    '-v',
    'ON_ERROR_STOP=1',
    '-U',
    'policy_candidate_role',
    '--no-password',
    '-d',
    'policy_candidate_r8',
    '-c',
)
SUMMARY = """
  SELECT json_build_object(
    'version', (SELECT max(version) FROM schema_migrations),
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


def read(k, sql):
    return json.loads(k(*READ, "BEGIN READ ONLY; SET LOCAL statement_timeout='3s';" + sql + ' ROLLBACK;'))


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
    if (before.project_volumes, before.per_task_training) == (
        after.project_volumes,
        after.per_task_training,
    ):
        return
    status = read(k, SUMMARY)
    # 40 is possible after a failed migration. A retry applies 41 and
    # revalidates the API. The previous version also works with empty additions.
    if status['version'] not in (39, 40, 41):
        raise RuntimeError('unexpected Policy schema for this transition')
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
