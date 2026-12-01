#!/usr/bin/env python3
"""Reproduce missing-workspace usage without a production account or database."""
import argparse
import importlib.util
import os
from pathlib import Path
import subprocess
import uuid

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'target/review-r31s-unbound'


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--policy',type=Path,default=ROOT);args=parser.parse_args()
    OUT.mkdir(mode=0o700,parents=True,exist_ok=True)
    pg=module('r31s_pg',ROOT/'scripts/review/r25-regressions/run-policy.py')
    review=module('r31s_go',ROOT/'scripts/review/r31j-admission-review.py');review.OUT=OUT
    with pg.isolated_postgres(OUT) as (base,env):
        database='r31s_review_'+uuid.uuid4().hex[:12]
        def sql(statement):
            subprocess.run([str(pg.PG),base+'postgres?sslmode=disable','-v','ON_ERROR_STOP=1','-tAc',statement],env=env,check=True,capture_output=True,timeout=15)
        sql('CREATE DATABASE '+database)
        try:
            return review.run_go(args.policy/'services/lab-policy','./internal/httpapi',
                'internal/httpapi/coordinator_r31s_unbound_test.go','r31s-unbound-usage_test.go',
                'TestCoordinatorR31S|TestR31S|TestR31WorkspaceUsageOwnershipBuildAndUnknowns',
                {**env,'LAB_POLICY_TEST_DSN':base+database+'?sslmode=disable','GOTOOLCHAIN':'local','GOPROXY':'off'},'policy')
        finally:sql('DROP DATABASE '+database+' WITH (FORCE)')


if __name__=='__main__':raise SystemExit(main())
