"""Verify the aggregate-only operations query on the disposable Policy schema."""

import json
from pathlib import Path
import subprocess

QUERY = (Path(__file__).resolve().parents[2] / 'operations/lab_health/gpu_history.sql').read_text()


def exercise_history(db):
    setup = """
        BEGIN;
        CREATE TEMP TABLE gpu_history_cursor AS SELECT * FROM public.gpu_history_cursor WITH NO DATA;
        CREATE TEMP TABLE gpu_history_hours AS SELECT * FROM public.gpu_history_hours WITH NO DATA;
        SET LOCAL search_path = pg_temp, pg_catalog;
        INSERT INTO gpu_history_cursor (singleton, checkpoint) VALUES (true, '{}');
    """
    seeded = """
        UPDATE gpu_history_cursor SET checkpoint = jsonb_build_object(
            'Since', now()-interval '1 day', 'Received', now(), 'LastMeasured', now(),
            'Nodes', jsonb_build_object(
                'one', jsonb_build_object('At', now(), 'Cards',
                    '[{"Util":0,"Binding":{"Owner":"private"}},{"Util":null},{"Util":64}]'::jsonb),
                'two', jsonb_build_object('At', now()-interval '45 seconds',
                    'Cards', '[{"Util":21}]'::jsonb),
                'absent', jsonb_build_object('At', now(), 'Cards', null)));
        INSERT INTO gpu_history_hours (hour_at, capacity_ms, measured_ms, known_ms)
        SELECT date_trunc('hour', now())-i*interval '1 hour', 120, 90, 60 FROM generate_series(0,2) n(i);
    """
    probe = subprocess.run(
        ['psql', '-XqAt', db['LAB_POLICY_TEST_DSN'], '-v', 'ON_ERROR_STOP=1'],
        input='\n'.join([setup, QUERY, seeded, QUERY, 'ROLLBACK;']),
        env=db, timeout=10, check=True, text=True, stdout=subprocess.PIPE,
    )
    empty, data = map(json.loads, probe.stdout.splitlines())
    assert empty == dict(since=None, received=None, last=None, fresh=0, capacity=0, measured=0, known=0)
    assert data.keys() == empty.keys() and 'private' not in probe.stdout
    assert (data['fresh'], data['capacity'], data['measured'], data['known']) == (2, 240, 180, 120)
    print('PASS GPU history progress, two-hour totals and partial sensor coverage without attribution')
