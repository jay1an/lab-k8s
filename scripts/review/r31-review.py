#!/usr/bin/env python3
"""R31 focused synthetic integration review; no production credentials, cluster or user files."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'target/review-r31-chain'
GO='/home/jay1an/coder/tools/go/bin/go'


def go_result(result, name):
    (OUT/(name+'.log')).write_text(result.stdout+result.stderr)
    records=[]
    for line in result.stdout.splitlines():
        try: records.append(json.loads(line))
        except ValueError: pass
    cases=[r for r in records if r.get('Test') and r.get('Action') in ('pass','fail','skip')]
    for r in cases:
        print(json.dumps({'suite':name,'test':r['Test'],'action':r['Action']}),flush=True)
    if not cases or any(r['Action']=='skip' for r in cases):
        raise RuntimeError('required checks did not execute: '+(result.stdout+result.stderr)[-1800:])
    return result.returncode


def produce(source):
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        temp=Path(temp); cgroup=temp/'cgroup';cgroup.mkdir();(temp/'home').mkdir()
        for name,value in {'cgroup.controllers':'cpu memory','cpu.max':'800000 100000',
                           'cpu.stat':'usage_usec 1000000','memory.current':'244318208',
                           'memory.max':'17179869184','memory.stat':'file 62849024'}.items():
            (cgroup/name).write_text(value+'\n')
        env={**os.environ,'CODER_OWNER_ID':'11111111-1111-4111-8111-111111111111',
             'CODER_WORKSPACE_ID':'33333333-3333-4333-8333-333333333333','POD_NAME':'synthetic-pod',
             'WORKSPACE_HOME_VOLUME':'home-11111111111141118111111111111111'}
        r=subprocess.run(['python3',str(source/'deploy/workspace-observability-r31/workspace-status.py'),
            '--cgroup-root',str(cgroup),'--home',str(temp/'home'),'--interval','0.01','--expected-gpus','0',
            '--gpu-tool','/does-not-exist'],capture_output=True,text=True,check=True,timeout=5,env=env)
        data=json.loads(r.stdout)
        (OUT/'actual-producer.json').write_text(json.dumps(data))
        print(json.dumps({'suite':'actual-producer','captured':True,'cpu':data.get('cpu')}),flush=True)


def policy(source):
    spec=importlib.util.spec_from_file_location('private_pg',ROOT/'scripts/review/r25-regressions/run-policy.py')
    pg=importlib.util.module_from_spec(spec);spec.loader.exec_module(pg)
    database='r31_review_'+uuid.uuid4().hex[:12]
    with pg.isolated_postgres(OUT) as (base,env):
        def sql(text):
            subprocess.run([str(pg.PG),base+'postgres?sslmode=disable','-v','ON_ERROR_STOP=1','-tAc',text],
                           env=env,check=True,capture_output=True,timeout=15)
        sql('CREATE DATABASE '+database)
        try:
            with tempfile.TemporaryDirectory(dir=OUT) as temp:
                path=Path(temp)/'overlay.json'
                path.write_text(json.dumps({'Replace':{str(source/'services/lab-policy/internal/httpapi/coordinator_r31_test.go'):
                    str(ROOT/'scripts/review/r31-policy-chain_test.go')}}))
                env={**env,'GOTOOLCHAIN':'local','GOPROXY':'off','LAB_POLICY_TEST_DSN':base+database+'?sslmode=disable',
                     'R31_PRODUCER_FIXTURE':str(OUT/'actual-producer.json'),'R31_OUTPUT':str(OUT)}
                r=subprocess.run([GO,'test','-json','-overlay='+str(path),'./internal/httpapi',
                    '-run','TestR31|TestCoordinatorR31','-count=1','-timeout=50s'],cwd=source/'services/lab-policy',
                    capture_output=True,text=True,env=env,timeout=75)
                return go_result(r,'policy')
        finally: sql('DROP DATABASE '+database+' WITH (FORCE)')


def runtime(source):
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        path=Path(temp)/'overlay.json'
        path.write_text(json.dumps({'Replace':{str(source/'services/lab-runtime/internal/admission/coordinator_r31_test.go'):
            str(ROOT/'scripts/review/r31-runtime-public_test.go')}}))
        r=subprocess.run([GO,'test','-json','-overlay='+str(path),'./internal/admission',
            '-run','TestPublicVolumeClaimsMustBeApprovedAndReadOnly|TestCoordinatorR31','-count=1'],
            cwd=source/'services/lab-runtime',capture_output=True,text=True,timeout=50,
            env={**os.environ,'GOTOOLCHAIN':'local','GOPROXY':'off'})
        return go_result(r,'runtime')


def portal(source):
    source=source/'web/lab-portal'
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        temp=Path(temp);shutil.copytree(source/'src',temp/'src')
        for file in ('vite.config.ts','package.json','tsconfig.json'):shutil.copy2(source/file,temp/file)
        (temp/'node_modules').symlink_to(source/'node_modules',target_is_directory=True)
        shutil.copy2(ROOT/'scripts/review/r31-portal-chain.test.tsx',temp/'src/tests/coordinator-r31-chain.test.tsx')
        node='/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin'
        r=subprocess.run([node+'/node',str(temp/'node_modules/vitest/vitest.mjs'),'run',
            'src/tests/r31-disk-runtime.test.tsx','src/tests/coordinator-r31-chain.test.tsx','--reporter=dot'],
            cwd=temp,capture_output=True,text=True,timeout=40,
            env={**os.environ,'PATH':node+':'+os.environ['PATH'],'R31_API_RESPONSE':str(OUT/'actual-policy-response.json')})
        (OUT/'portal.log').write_text(r.stdout+r.stderr)
        print('\n'.join(line for line in (r.stdout+r.stderr).splitlines() if any(s in line for s in
            ('FAIL','Tests ','Test Files','TypeError','AssertionError'))),flush=True)
        return r.returncode


def nas(source):
    path=source/'deploy/candidate-artifacts/public-nas-r31/render_public_nas.py'
    spec=importlib.util.spec_from_file_location('r31_nas',path)
    renderer=importlib.util.module_from_spec(spec);spec.loader.exec_module(renderer)
    items=renderer.render(['11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222'])
    results=[]
    for pv in [item for item in items if item['kind']=='PersistentVolume']:
        claim=next(item for item in items if item['kind']=='PersistentVolumeClaim' and item['spec']['volumeName']==pv['metadata']['name'])
        expected={'namespace':claim['metadata']['namespace'],'name':claim['metadata']['name']}
        results.append({'pv':pv['metadata']['name'],'prebound_to_expected_claim':
                        all(pv['spec'].get('claimRef',{}).get(key)==value for key,value in expected.items())})
    (OUT/'nas-binding-probe.json').write_text(json.dumps(results,indent=2)+'\n')
    ok=all(result['prebound_to_expected_claim'] for result in results)
    print(json.dumps({'suite':'nas','pv_count':len(results),'all_prebound':ok}),flush=True)
    return int(not ok)


def startup(w1, w3):
    source=w3/'deploy/coder-pilot/workspace'
    cli=(source/'scripts/workspace-status.py').read_text()
    assert cli==(w1/'deploy/workspace-observability-r31/workspace-status.py').read_text()
    main=(source/'main.tf').read_text()
    prefix='export PATH="/tmp/coder-bin:$PATH"'
    assert prefix in main
    match=re.search(r'resource "coder_script" "workspace_startup".*?script\s*=\s*<<-SCRIPT\n(.*?)\n\s*SCRIPT',main,re.S)
    assert match
    stage=match.group(1).replace('${file("${path.module}/scripts/workspace-status.py")}',cli)
    with tempfile.TemporaryDirectory(dir=OUT) as directory:
        temp=Path(directory);home=temp/'home';home.mkdir();venv=temp/'image-tools';venv.mkdir();cg=temp/'cgroup';cg.mkdir()
        python=venv/'python3';python.write_text('#!/bin/sh\nexec '+shlex.quote(sys.executable)+' "$@"\n');python.chmod(0o755)
        for name,value in {'cgroup.controllers':'cpu memory','cpu.max':'800000 100000','cpu.stat':'usage_usec 0',
                           'memory.current':'1048576','memory.max':'17179869184','memory.stat':'file 0'}.items():
            (cg/name).write_text(value+'\n')
        prefix=prefix.replace('/tmp/coder-bin',str(temp/'bin'))
        stage=stage.replace('/tmp/coder-bin',str(temp/'bin'))
        env={**os.environ,'HOME':str(home),'PATH':str(venv)+':'+os.environ['PATH'],
             'WORKSPACE_HOME_VOLUME':'registered-volume','CODER_OWNER_ID':'11111111-1111-4111-8111-111111111111',
             'CODER_WORKSPACE_ID':'33333333-3333-4333-8333-333333333333','POD_NAME':'synthetic-pod','EXPECTED_GPUS':'0'}
        subprocess.run(['/bin/sh','-ec',prefix+'\n'+stage],env=env,check=True,capture_output=True,text=True,timeout=5)
        query='command -v python3; workspace-status --format json --interval 0.01 --gpu-tool /does-not-exist --cgroup-root '+shlex.quote(str(cg))
        result=subprocess.run(['/bin/sh','-ec',prefix+'\n'+query],env=env,check=True,capture_output=True,text=True,timeout=5)
        lines=result.stdout.splitlines();assert lines[0]==str(python)
        doc=json.loads(lines[-1]);assert doc['owner_id']==env['CODER_OWNER_ID']
        assert doc['disk']['volume']=='registered-volume' and doc['cpu']['limit_vcpu']==8
    result={'suite':'startup','script_matches_w1':True,'image_path_preserved':True,'ordinary_cli_executed':True}
    (OUT/'startup-stage.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result),flush=True)
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--part',choices=('all','producer','policy','runtime','portal','nas','startup'),default='all')
    for name,tree in [('w1','w1-platform-storage'),('w2','w2-round6-auth-evidence'),('w3','w3-round6-joint'),('w4','w4-round6-joint')]:
        parser.add_argument('--'+name,type=Path,default=Path('/home/jay1an/coder/worktrees')/tree)
    args=parser.parse_args();OUT.mkdir(mode=0o700,parents=True,exist_ok=True)
    results={}
    if args.part in ('all','producer'):produce(args.w1)
    if args.part in ('all','policy'):results['policy']=policy(args.w2)
    if args.part in ('all','runtime'):results['runtime']=runtime(args.w3)
    if args.part in ('all','portal'):results['portal']=portal(args.w4)
    if args.part in ('all','nas'):results['nas']=nas(args.w3)
    if args.part in ('all','startup'):results['startup']=startup(args.w1,args.w3)
    previous=json.loads((OUT/'review.json').read_text()) if (OUT/'review.json').exists() else {}
    previous.update(results)
    (OUT/'review.json').write_text(json.dumps(previous,indent=2)+'\n')
    return int(any(results.values()))


if __name__=='__main__':raise SystemExit(main())
