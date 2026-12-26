"""Compatibility checks for switching the account and training services.

The three initial training users are not the whole roster. Check aggregate
state in one read-only Policy transaction. No commands, names, IDs, personal
data or credentials are fetched. A rollback never drops a database migration.
"""

import json
from pathlib import Path

from policy_summary import read

CATALOG = Path(__file__).resolve().parents[3] / 'services/lab-policy/internal/model/student_access.json'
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
    if not (before.project_volumes or after.project_volumes):
        return  # Older rollback paths have their own pre-migration schema.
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
