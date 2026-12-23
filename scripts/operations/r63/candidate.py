"""Replace only the verified R58 per-workspace Python script, keeping the existing Terraform archive."""
import fcntl
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import uuid

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'r58'))
import templates as src
from templates import svc,root,digest,r,require

folder=root/'target/r63/templates'
tool_sha='4c2b6d65a43204daff9b6d519abd5bbe1a90c514168ad365fc6427d469edab4e'
prior_sha='b09299473b611468139775f2eab330bf3890e92f73ebbefd514e71d35f709fe8'
source='scripts/student_env.py'
pins={r.cpu:'0a8c995fe8c8fb3ead7518ce64da333d5d6a11a254fa592c34a20c841a019d3e',
      r.gpu:'6d9e5d144813cc59eeb4ffe42cf0eb8287b5f92e0993e32b41050c09bb0c4406'}


def build(name):
    base=src.build(name)
    tool=(root/'deploy/workspace-images/student-env/student_env.py').read_bytes()
    require(digest(base)==pins[name] and digest(tool)==tool_sha,'unexpected template or Python revision')
    output=io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(base)) as tf,tarfile.open(fileobj=output,mode='w') as dst:
        require(tf.getnames().count(source)==1,'missing environment tool')
        for member in tf:
            file=tf.extractfile(member) if member.isfile() else None
            if member.name==source:
                require(file and digest(file.read())==prior_sha,'unexpected R58 script')
                file=io.BytesIO(tool)
                member.size=len(tool)
            dst.addfile(member,file)
    return output.getvalue()


def marker(name):
    return folder/(name+'-'+digest(build(name))[:14]+'.json')


def version(name):
    row=json.loads(marker(name).read_text())
    require(row['original']==svc.versions[name] and row['sha']==digest(build(name)),'candidate drift')
    return str(uuid.UUID(row['id']))


def previous():
    return {n:dict(r.old[n],new_version=svc.versions[n]) for n in pins}


def stage():
    require({n:src.version(n) for n in pins}==svc.versions,'unexpected R58 markers')
    svc.pin.verify(svc.versions)
    with src.maintenance() as token:
        for name in pins:
            src.tpl.t.stage(token,build(name),previous()[name],marker(name),name,'r63-python-',existing_exchange=True)
            print(name,'candidate',version(name))


if __name__=='__main__':
    os.umask(0o077)
    require(sys.argv[1:] in (['--build'],['--stage']),'choose --build or --stage')
    require(svc.k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (folder/'stage.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for n in pins:
            print(n,'template SHA-256',digest(build(n)))
        if sys.argv[1]=='--stage':
            stage()
