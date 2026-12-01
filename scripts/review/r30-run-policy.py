#!/usr/bin/env python3
"""Run R30 response boundaries in an owned scratch PostgreSQL database."""
import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--producer-fixtures', type=Path)
    parser.add_argument('--summary-boundary', action='store_true')
    args = parser.parse_args()
    source = args.source.resolve()/'services/lab-policy'
    spec = importlib.util.spec_from_file_location('private_pg', ROOT/'scripts/review/r25-regressions/run-policy.py')
    pg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pg)
    out = ROOT/'target/review-r30'
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = 'r30_review_'+uuid.uuid4().hex[:12]
    with pg.isolated_postgres(out) as (base, env):
        def sql(text):
            subprocess.run([str(pg.PG), base+'postgres?sslmode=disable', '-v', 'ON_ERROR_STOP=1', '-tAc', text],
                           env=env, check=True, capture_output=True, timeout=15)
        sql('CREATE DATABASE '+database)
        try:
            with tempfile.TemporaryDirectory(dir=out, prefix='overlay-') as temp:
                overlay = Path(temp)/'overlay.json'
                replacements = {
                    str(source/'internal/httpapi/coordinator_r30_boundaries_test.go'):
                    str(ROOT/'scripts/review/r30-policy-boundaries_test.go')}
                pattern = 'TestCoordinatorR30|TestR30NFSHomeObservationAndLocation'
                test_env = {**env,'GOTOOLCHAIN':'local','GOPROXY':'off','LAB_POLICY_TEST_DSN':base+database+'?sslmode=disable'}
                if args.producer_fixtures:
                    replacements[str(source/'internal/httpapi/coordinator_r30f_producer_test.go')] = str(ROOT/'scripts/review/r30f-producer-api_test.go')
                    pattern += '|TestCoordinatorStorageProducerR30F'
                    test_env['R30_PRODUCER_CASES'] = str(args.producer_fixtures.resolve(strict=True))
                if args.summary_boundary:
                    replacements[str(source/'internal/httpapi/coordinator_r30_summary_test.go')] = str(ROOT/'scripts/review/r30-summary-home_test.go')
                overlay.write_text(json.dumps({'Replace': replacements}))
                result = subprocess.run(['/home/jay1an/coder/tools/go/bin/go','test','-json','-overlay='+str(overlay),
                    './internal/httpapi','-run',pattern,
                    '-count=1','-timeout=40s'], cwd=source, capture_output=True, text=True, timeout=75,
                    env=test_env)
                (out/'policy-boundaries.log').write_text(result.stdout+result.stderr)
                events=[]
                for line in result.stdout.splitlines():
                    try: events.append(json.loads(line))
                    except ValueError: pass
                tests=[e for e in events if e.get('Test') and e.get('Action') in ('pass','fail','skip')]
                for e in tests: print(json.dumps({'action':e['Action'],'test':e['Test']}))
                for e in events:
                    if e.get('Action')=='output' and any(s in e.get('Output','') for s in
                        ('accepted as a valid','persisted as','HTTP 409 still','actual producer document rejected')):
                        print(e['Output'].strip())
                if not tests or any(e['Action']=='skip' for e in tests):
                    raise RuntimeError('required database checks did not execute: '+(result.stdout+result.stderr)[-1800:])
                return result.returncode
        finally:
            sql('DROP DATABASE '+database+' WITH (FORCE)')


if __name__ == '__main__':
    raise SystemExit(main())
