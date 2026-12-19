"""Quiesced two-file synthetic round trip. No production backup or secret."""
from pathlib import Path
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from exchange_trial_web import ROOT, remote, send, check, get, k

from exchange_longhorn import execution

def run(rows):
    check(subprocess.check_output(['findmnt','-no','SOURCE','/mnt/nas'],text=True).strip()
          =='192.168.1.201:/nas','NAS target')
    fixtures=json.loads((ROOT/'docs/coordination/workers/r50-exchange/fixtures.json').read_text())
    pods=json.loads(k('get','pods','-o','json'))['items']
    with tempfile.TemporaryDirectory(dir='/dev/shm') as tmp, tempfile.TemporaryDirectory(
            dir='/mnt/nas',prefix='r50-encrypted-') as nas:
        keys=[os.urandom(32) for _ in rows]
        for i,r in enumerate(rows):
            check(re.fullmatch(r'ex50-[a-f0-9]{10}-'+str(i),r['name']),'trial name')
            sid=r['name']
            claim=get('pvc',sid)
            check(claim['metadata']['labels']['lab.example/trial']==sid[:-2] and
                  claim['spec']['volumeName']==r['handle'],'trial volume')
            users=[p for p in pods if any(v.get('persistentVolumeClaim',{}).get('claimName')==sid
                                          for v in p['spec']['volumes'])]
            check(sorted(p['metadata']['name'] for p in users)==[sid+'-dav',sid+'-ws'] and
                  all(p['spec']['containers'][0]['command'][-1]=='import time;time.sleep(1450)'
                      for p in users),'writers still attached')
            volume=Path(tmp)/sid
            src=volume/'files'
            src.mkdir(parents=True)
            binding=fixtures[i]['binding']
            check(binding['posix_uid']==r['uid'],'identity mismatch')
            ws=sid+'-ws'
            files=['same.bin','cloud.bin']
            remote(ws,"import os;assert sorted(os.listdir('/exchange/files'))==['cloud.bin','same.bin']")
            for name in files:
                data=remote(ws,f"import sys;sys.stdout.buffer.write(open('/exchange/files/{name}','rb').read())")
                check(len(data)==1048591+i,'size')
                (src/name).write_bytes(data)
            check((src/files[0]).read_bytes()==(src/files[1]).read_bytes()[::-1],'two-way data')
            key=Path(tmp)/(sid+'.key')
            with key.open('xb') as f:
                os.fchmod(f.fileno(),0o600)
                f.write(keys[i])
            state=dict(binding,verified=True,state='stopped',collector='coordinator')
            snapshots=[]
            for attempt in range(2):
                result=execution.backup_once(binding,volume,None,nas,key,state,enabled=True)
                check(result['verified'] and result['snapshot'] not in snapshots,'distinct backups')
                snapshots.append(result['snapshot'])
            for attempt,snapshot in enumerate(snapshots):
                dest=Path(tmp)/(sid+'-recovery-'+str(attempt))
                report=execution.restore_isolated(binding,snapshot,nas,key,dest,volume)
                check(report['verified'] and report['files']==2,'restore')
                for name in files:
                    check((src/name).read_bytes()==(dest/name).read_bytes(),'restored content')
            print('PASS two consecutive backups and independent restores',i)
            out='restore-'+secrets.token_hex(6)
            remote(ws,f"import os;os.mkdir('/exchange/{out}',0o700)")
            for name in files:
                expected=hashlib.sha256((src/name).read_bytes()).hexdigest()
                send(ws,f'/exchange/{out}/{name}',(dest/name).read_bytes())
                actual=remote(sid+'-dav',f"import hashlib;print(hashlib.sha256(open('/data/{out}/{name}','rb').read()).hexdigest())")
                check(actual.decode().strip()==expected,'cross-node digest')
            print('PASS encrypted NAS, restore to new directory, peer read',i,report['bytes'])

if __name__=='__main__':
    run(json.loads(Path(sys.argv[1]).read_text()))
