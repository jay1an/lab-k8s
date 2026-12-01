#!/usr/bin/env python3
"""Reproduce registered Home facts and the complete two-stage admission flow offline."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import uuid

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'target/review-r31j-admission'
GO='/home/jay1an/coder/tools/go/bin/go'


def run_go(source,package,relative,fixture,pattern,env,name):
    with tempfile.TemporaryDirectory(dir=OUT) as directory:
        overlay=Path(directory)/'overlay.json'
        overlay.write_text(json.dumps({'Replace':{str(source/relative):str(ROOT/'scripts/review'/fixture)}}))
        result=subprocess.run([GO,'test','-json','-overlay='+str(overlay),package,'-run',pattern,'-count=1','-timeout=45s'],
            cwd=source,env=env,capture_output=True,text=True,timeout=70)
        (OUT/(name+'.log')).write_text(result.stdout+result.stderr)
        cases=[]
        for line in result.stdout.splitlines():
            try:r=json.loads(line)
            except ValueError:continue
            if r.get('Test') and r.get('Action') in ('pass','fail','skip'):
                cases.append(r);print(json.dumps({'suite':name,'test':r['Test'],'action':r['Action']}),flush=True)
        if not cases or any(r['Action']=='skip' for r in cases):
            raise RuntimeError('checks did not execute: '+(result.stdout+result.stderr)[-1800:])
        return result.returncode


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy',type=Path,default=ROOT)
    parser.add_argument('--runtime',type=Path,default=ROOT)
    args=parser.parse_args();OUT.mkdir(mode=0o700,parents=True,exist_ok=True)
    (OUT/'actual-home-decision.json').unlink(missing_ok=True)
    spec=importlib.util.spec_from_file_location('private_pg',ROOT/'scripts/review/r25-regressions/run-policy.py')
    pg=importlib.util.module_from_spec(spec);spec.loader.exec_module(pg)
    results={}
    with pg.isolated_postgres(OUT) as (base,env):
        db='r31j_review_'+uuid.uuid4().hex[:12]
        def sql(text):
            subprocess.run([str(pg.PG),base+'postgres?sslmode=disable','-v','ON_ERROR_STOP=1','-tAc',text],
                           env=env,check=True,capture_output=True,timeout=15)
        sql('CREATE DATABASE '+db)
        try:
            test_env={**env,'LAB_POLICY_TEST_DSN':base+db+'?sslmode=disable','GOTOOLCHAIN':'local','GOPROXY':'off','R31_OUTPUT':str(OUT)}
            results['policy']=run_go(args.policy/'services/lab-policy','./internal/httpapi',
                'internal/httpapi/coordinator_r31j_home_test.go','r31j-decision-home_test.go','TestCoordinatorR31J',test_env,'policy')
        finally:sql('DROP DATABASE '+db+' WITH (FORCE)')
    if not (OUT/'actual-home-decision.json').exists():raise RuntimeError('real Policy decision was not produced')
    results['runtime']=run_go(args.runtime/'services/lab-runtime','./internal/admission',
        'internal/admission/coordinator_r31j_pipeline_test.go','r31j-admission-pipeline_test.go','TestCoordinatorR31J',
        {**os.environ,'GOTOOLCHAIN':'local','GOPROXY':'off','R31J_DECISION':str(OUT/'actual-home-decision.json')},'runtime')
    (OUT/'review.json').write_text(json.dumps(results,indent=2)+'\n')
    return int(any(results.values()))


if __name__=='__main__':raise SystemExit(main())
