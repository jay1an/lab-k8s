#!/usr/bin/env python3
"""Check actual Policy desired JSON through Runtime Client/mapping/quota, using private PG."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import uuid

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'target/review-r31n-quota'


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy',type=Path,default=ROOT)
    parser.add_argument('--runtime',type=Path,default=ROOT)
    args=parser.parse_args();OUT.mkdir(mode=0o700,parents=True,exist_ok=True)
    (OUT/'actual-desired.json').unlink(missing_ok=True)
    (OUT/'review.json').unlink(missing_ok=True)
    pg=module('r31n_private_pg',ROOT/'scripts/review/r25-regressions/run-policy.py')
    review=module('r31n_go_overlay',ROOT/'scripts/review/r31j-admission-review.py');review.OUT=OUT
    results={}
    with pg.isolated_postgres(OUT) as (base,env):
        database='r31n_review_'+uuid.uuid4().hex[:12]
        def sql(statement):
            subprocess.run([str(pg.PG),base+'postgres?sslmode=disable','-v','ON_ERROR_STOP=1','-tAc',statement],
                           env=env,check=True,capture_output=True,timeout=15)
        sql('CREATE DATABASE '+database)
        try:
            results['policy']=review.run_go(args.policy/'services/lab-policy','./internal/httpapi',
                'internal/httpapi/coordinator_r31n_producer_test.go','r31n-desired-producer_test.go',
                'TestCoordinatorR31N|TestR31NBulk',
                {**env,'LAB_POLICY_TEST_DSN':base+database+'?sslmode=disable','GOTOOLCHAIN':'local','GOPROXY':'off','R31_OUTPUT':str(OUT)},'policy')
        finally:sql('DROP DATABASE '+database+' WITH (FORCE)')
    if not (OUT/'actual-desired.json').exists():raise RuntimeError('actual Policy snapshot was not produced')
    results['runtime']=review.run_go(args.runtime/'services/lab-runtime','./internal/controller',
        'internal/controller/coordinator_r31n_consumer_test.go','r31n-quota-consumer_test.go',
        'TestCoordinatorR31N',
        {**os.environ,'GOTOOLCHAIN':'local','GOPROXY':'off','R31N_DESIRED':str(OUT/'actual-desired.json')},'runtime')
    (OUT/'review.json').write_text(json.dumps(results,indent=2)+'\n')
    return int(any(results.values()))


if __name__=='__main__':raise SystemExit(main())
