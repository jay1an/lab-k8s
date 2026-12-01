#!/usr/bin/env python3
"""Small synthetic producer checks; never read real disks, credentials or devices."""
import argparse
import importlib.util
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source',type=Path,default=Path('/home/jay1an/coder/worktrees/w1-platform-storage'))
args=parser.parse_args()
source=args.source/'deploy/workspace-observability-r31/workspace-status.py'
spec=importlib.util.spec_from_file_location('status',source)
status=importlib.util.module_from_spec(spec);spec.loader.exec_module(status)
checks=[]
with tempfile.TemporaryDirectory() as directory:
    root=Path(directory);cg=root/'cgroup';cg.mkdir();home=root/'home';home.mkdir()
    for name,value in {'cgroup.controllers':'cpu memory','cpu.max':'800000 100000',
        'cpu.stat':'usage_usec 0','memory.current':'1048576','memory.max':'17179869184','memory.stat':'file 0'}.items():
        (cg/name).write_text(value+'\n')
    real_sleep=time.sleep
    with patch.object(status,'cpu_usage_usec',side_effect=[1000000,1020000]), \
         patch.object(status.time,'sleep',side_effect=lambda _:real_sleep(0.2)):
        started=time.monotonic();doc=status.sample(cg,home,0,0.01,'/does-not-exist');elapsed=time.monotonic()-started
    cpu=doc['cpu'];measured=cpu.get('usage_vcpu',cpu.get('usage',{}).get('vcpu'))
    expected=0.02/elapsed
    checks.append({'name':'use-actual-elapsed-time','pass':measured is not None and abs(measured-expected)<expected*0.25,
                   'reported_vcpu':measured,'actual_vcpu':round(expected,4)})
    (cg/'cpu.max').write_text('malformed\n')
    invalid=status.parse_cpu_max(cg)
    checks.append({'name':'malformed-cpu-is-unknown','pass':invalid['status']=='unknown','status':invalid['status']})
    disk=status.read_disk(home)
    checks.append({'name':'disk-includes-used-bytes','pass':type(disk.get('used_bytes')) is int})
out=ROOT/'target/review-r31-chain';out.mkdir(mode=0o700,exist_ok=True)
(out/'producer-boundaries.json').write_text(json.dumps(checks,indent=2)+'\n')
for check in checks:print(json.dumps(check))
raise SystemExit(int(any(not x['pass'] for x in checks)))
