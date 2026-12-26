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
        CREATE TEMP TABLE home_backup_settings AS SELECT * FROM public.home_backup_settings WITH NO DATA;
        CREATE TEMP TABLE home_backup_scheduled AS SELECT * FROM public.home_backup_scheduled WITH NO DATA;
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
    """
    result = subprocess.run(
        ['psql', '-XqAt', db['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1'],
        input=setup + QUERY.read_text() + '\nROLLBACK;\n',
        text=True,
        stdout=subprocess.PIPE,
        env=db,
        check=True,
        timeout=10,
    )
    counts = json.loads(result.stdout)
    # One current platform schedule, one weekly and one enabled/manual.
    # Missing = retired claim, retired PV, absent, wrong job for weekly.
    if counts != dict(total=13, current=3, stale=2, missing=4, initial=1, failed=1, pending=1, late=1):
        raise AssertionError(f'unexpected receipt summary {counts!r}')
    print('PASS separate Home receipt health, current bindings and personal schedules')
