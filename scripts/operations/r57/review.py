"""R57 private pilot review via the Policy API. Only the known CPU fixture and QA identities."""
import contextlib
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import uuid

import requests

sys.path.insert(0,str(Path(__file__).resolve().parent))
import pilot as p
from pilot import require
import maintenance_host as pinned

IMAGE='9e51f69c-f8f8-4299-91a6-53177352001b'
CHECKS={'shell','python','pip','venv','coder_tini','cleanup'}
PERSONAL='/personal-images'
ADMIN='/admin'+PERSONAL


def validate(row,owner):
    require(row['id']==IMAGE and row['owner_id']==owner and row['name']=='R57 CPU · '+p.student,
            'wrong owner or image')
    require(row['source']=='upload' and row['pool']=='cpu' and row['visibility']=='private'
            and row['allow_public'] is False and row['digest']==pinned.PIN==p.pin
            and row['size_bytes']==1745814528,'unexpected artifact or visibility')
    require(row['status'] in ('pending','preparing','ready') and row.get('jupyter') is True,
            'not eligible for the pilot')
    checks=row.get('checks') or []
    require(len(checks)==len(CHECKS) and {c['name'] for c in checks}==CHECKS
            and all(c['ok'] is True for c in checks),'probe evidence incomplete')


def queue(admin_id):
    # Observe only. Policy owns all state transitions.
    sql="""SELECT j.action,j.status,p.status,
            CASE WHEN p.approved_by IS NULL AND p.approved_at IS NULL AND p.approved_digest='' THEN 'none'
            WHEN p.approved_by=$$%s$$::uuid AND
            p.approved_at IS NOT NULL AND p.approved_digest=p.digest THEN 'verified' ELSE 'unexpected' END,j.digest=p.digest
            FROM personal_images p JOIN personal_image_jobs j ON p.id=j.image_id"""%uuid.UUID(admin_id)
    output=subprocess.check_output([p.pg/'postgresql/16/bin/psql','-XAt','-v','ON_ERROR_STOP=1',
        '-h',p.state,'-U','labpolicy','-d','postgres','-c',sql],
        env={'LD_LIBRARY_PATH':str(p.pg/'x86_64-linux-gnu')},text=True)
    line,=output.splitlines()
    action,status,stage,approved,same=line.split('|')
    require(same=='t','queue digest drift')
    if action=='probe':
        require((status,stage,approved)==('completed','pending','none'),'unexpected probe record')
    else:
        require(action=='prepare' and approved=='verified' and (status,stage) in
                (('pending','pending'),('completed','ready')),'unexpected preparation record')
    print('Private pilot',action,status,'image',stage,'approval verified',approved=='verified')
    return action,status


@contextlib.contextmanager
def verified():
    require(os.geteuid()!=0 and p.socket.gethostname().split('.')[0]=='lab-control-01','use 01 operator account')
    require(p.w.a['username']==p.student and p.w.a['coder_user_id']==p.w.b['coder_uuid'],'pilot binding drift')
    require((p.state/'pg/PG_VERSION').is_file(),'no pilot database')
    archive=p.state/'artifacts/blobs'/(p.pin[7:]+'.oci')
    require(archive.is_file() and not archive.is_symlink() and archive.stat().st_size==pinned.ARCHIVE_SIZE,'archive changed')
    with archive.open('rb') as src:
        require(hashlib.file_digest(src,'sha256').hexdigest()==pinned.ARCHIVE_SHA,'archive content changed')
    accounts=list(p.identity.cloud['accounts']())
    admin,=[a for a,roles in accounts if 'admin' in roles and a['username']=='r8-admin']
    other,=[a for a,roles in accounts if 'admin' not in roles and a['username']=='r22b']
    with contextlib.ExitStack() as stack:
        student,reviewer,second=[stack.enter_context(p.identity.login(a)) for a in (p.w.a,admin,other)]
        require(p.w.read(student)['status']=='stopped','student workspace active')
        api,env,read,lease=stack.enter_context(p.servers(student,reviewer))
        prefix='http://'+env['LAB_POLICY_PUBLIC_LISTEN']+p.platform
        client=stack.enter_context(requests.Session())
        client.trust_env=False
        def query(actor,path,*,payload=None,expected=(200,)):
            headers={'Coder-Session-Token':p.session_token(actor)}
            if payload is not None:
                headers['Idempotency-Key']=str(uuid.uuid4())
            result=client.request('GET' if payload is None else 'POST',prefix+path,headers=headers,
                    json=payload,timeout=30,allow_redirects=False)
            require(result.status_code in expected,path+' unexpected HTTP '+str(result.status_code))
            return result.json() if result.status_code==200 else None
        query(second,PERSONAL,expected=(401,403))
        query(student,ADMIN,expected=(403,))
        print('PASS other student outside pilot, pilot student has no admin access')
        own,=api()['items']
        row,=query(reviewer,ADMIN)['items']
        validate(row,p.w.b['coder_uuid'])
        require(own['id']==IMAGE and own['digest']==p.pin and own['status']==row['status']
                and own['visibility']=='private' and own['allow_public'] is False,'owner view mismatch')
        print('PASS owner, six required CPU checks, Jupyter, normalized archive and private visibility')
        def approve():
            approved=query(reviewer,ADMIN+'/'+IMAGE+'/approve',payload={
                'digest':p.pin,'reason':'R57 单账号 CPU 试点。已核对上传来源、环境检查和私有范围。'})
            validate(approved,p.w.b['coder_uuid'])
        yield admin['coder_user_id'],approve,api,env,read,lease


def main():
    require(sys.argv[1:] in (['--check'],['--approve']),'use --check or --approve')
    with p.single_runner(p.state,'review'):
        with verified() as (admin_id,approve,*_):
            action,status=queue(admin_id)
            if sys.argv[1]=='--approve' and action=='probe':
                approve()
                require(queue(admin_id)==('prepare','pending'),'approval not recorded')
                print('PASS private pilot approval only, no nodes or workspaces modified')


if __name__=='__main__':
    main()
