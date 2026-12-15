"""Run from W2 checkout. Real Nextcloud HTTP, disposable accounts and storage."""
from pathlib import Path
import sys, shutil, hashlib, re, json
import requests

central=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(central/'deploy/platform/nextcloud/library'))
from integration_test import Case, DEFAULT_REVIEW

def main(recovery=False, receipts=False):
    c=Case(DEFAULT_REVIEW)
    try:
        c.setup()
        src=Path('deploy/coder-candidate/r45/thesis/lab_papers')
        shutil.copytree(src,c.instance/'nextcloud/apps/lab_papers')
        c.occ('app:enable','lab_papers')
        for role,user in [('students','student1'),('students','student2'),('teachers','admin')]:
            gid=hashlib.sha256(('1_0_/lab-'+role).encode()).hexdigest()
            if user!='student2': c.occ('group:add',gid)
            c.occ('group:adduser',gid,user)
        def login(user,pw):
            s=requests.Session()
            s.trust_env=False
            s.headers['Origin']=c.base
            r=s.get(c.base+'/login',timeout=15)
            tok=re.search('data-requesttoken="([^"]+)"',r.text)[1]
            s.post(c.base+'/login',data=dict(user=user,password=pw,requesttoken=tok),headers={'requesttoken':tok},timeout=20)
            r=s.get(c.base+'/ocs/v2.php/cloud/user?format=json',headers={'OCS-APIRequest':'true'},timeout=15)
            print(user,'authenticated',r.status_code,flush=True)
            assert r.json()['ocs']['data']['id']==user
            return s
        path=c.base+'/index.php/apps/lab_papers/'
        def page(s,year=None):
            r=s.get(path,params={'year':year},allow_redirects=False,timeout=15)
            print('paper page',r.status_code,flush=True)
            assert r.status_code==200 and '论文' in r.text
            return r.text
        def token(text):
            return re.search(r'name="requesttoken" value="([^"]+)"',text)[1]
        s=login('student1','Tmp-Student1-9x')
        first=page(s)
        assert '毕业论文' not in first and 'name="category"' not in first and 'name="year"' in first, 'Expected publication year form'
        for year in ('','20xx','9999'):
            invalid=s.post(path+'submit',data=dict(title='无效年份',year=year,requesttoken=token(page(s))),
                           files={'attachment':('invalid.pdf',b'invalid')},timeout=20)
            assert invalid.status_code in (400,422)
        for year in ('2024','2025'):
            r=s.post(path+'submit',data=dict(title='同名论文',year=year,body='正文',requesttoken=token(page(s))),
                     files={'attachment':('论文 #1.pdf',year.encode())},timeout=20)
            assert '提交成功' in r.text
        assert page(s).count('同名论文')>=2
        other=login('student2','Tmp-Student2-9x')
        assert '同名论文' not in page(other)
        teacher=login('admin','R45-Library-Temp-9x')
        html=page(teacher)
        ids=set(re.findall(r'/confirm/([a-f0-9]{24})',html))
        assert len(ids)==2
        by_year={}
        for year in ('2024','2025'):
            matches=re.findall(r'/confirm/([a-f0-9]{24})',page(teacher,year))
            assert len(matches)==1
            by_year[year]=matches[0]
        assert set(by_year.values())==ids
        chosen=by_year['2024']
        if recovery:
            # A receiver can leave an incomplete batch even when its manifest looks plausible.
            root=c.instance/'data/lab_papers'
            dest=root/'archive-receive'/chosen
            dest.mkdir(parents=True)
            meta=json.loads((root/'papers'/(chosen+'.json')).read_text())
            manifest=dict(submission_id=chosen,owner_id=meta['owner_id'],title=meta['title'],
                          year=meta['year'],body=meta['body'],publication='',doi='',archived_by='admin',
                          state='QUEUED_FOR_WATCHER',immutable_submission=False,
                          files=[dict(name=meta['attachment'],sha256=meta['sha256'])])
            for case in ('missing','changed','same-size','link','wrong-year','wrong-owner','wrong-id','valid'):
                manifest.update(year=meta['year'],owner_id=meta['owner_id'],submission_id=chosen)
                attachment=dest/meta['attachment']
                attachment.unlink(missing_ok=True)
                if case=='link':
                    attachment.symlink_to(root/'files'/chosen/meta['attachment'])
                elif case=='same-size':
                    attachment.write_bytes(b'2023')
                elif case!='missing':
                    attachment.write_bytes(b'bad' if case=='changed' else b'2024')
                if case=='wrong-owner':
                    manifest['owner_id']='student2'
                if case=='wrong-id':
                    manifest['submission_id']='0'*24
                if case=='valid':
                    manifest['archived_by']='original-teacher'
                if case=='wrong-year':
                    manifest['year']=2025
                (dest/'MANIFEST.json').write_text(json.dumps(manifest))
                r=teacher.post(path+'confirm/'+chosen,data={'requesttoken':token(html)},timeout=15)
                state=json.loads((root/'papers'/(chosen+'.json')).read_text())['state']
                print('recovery',case,r.status_code,state,flush=True)
                assert json.loads((dest/'MANIFEST.json').read_text())==manifest
                if case!='valid':
                    assert state=='PENDING' and r.status_code in (409,503)
                    continue
                assert r.status_code==200 and state=='QUEUED_FOR_WATCHER'
                saved=(root/'papers'/(chosen+'.json')).read_bytes()
                assert json.loads(saved)['archived_by']=='original-teacher'
                dest.rename(c.root/'consumed')
                retry=teacher.post(path+'confirm/'+chosen,data={'requesttoken':token(html)},timeout=15)
                assert retry.status_code==200 and not dest.exists()
                assert (root/'papers'/(chosen+'.json')).read_bytes()==saved
                print('PASS recovered once, original approver retained')
            return
        for _ in range(2):
            r=teacher.post(path+'confirm/'+chosen,data={'requesttoken':token(html)},timeout=15)
            assert r.status_code==200
            html=page(teacher)
        receive=c.instance/'data/lab_papers/archive-receive'
        assert {p.name for p in receive.iterdir()}=={chosen}
        record=json.loads((receive/chosen/'MANIFEST.json').read_text())
        assert str(record['year'])=='2024' and record['submission_id']==chosen
        assert (receive/chosen/'论文 #1.pdf').read_bytes()==b'2024'
        print('PASS same title across two years, selected year delivered once')
        if receipts:
            # Synthetic evidence only. The production app will see a read-only mount.
            folder=c.root/'receipts'
            folder.mkdir()
            c.occ('config:app:set','lab_papers','receipt_root','--value='+str(folder))
            proof=folder/(chosen+'.json')
            def completed(user):
                return '已归档' in page(user,'2024')
            import datetime
            good=dict(version=1,state='ARCHIVED',submission_id=chosen,owner_id=record['owner_id'],
                      year=2024,sha256=hashlib.sha256(b'2024').hexdigest(),
                      archived_at=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'))
            assert not completed(s)
            proof.write_text('{')
            assert not completed(teacher)
            for key,bad in [('version',2),('state','PENDING'),('submission_id',by_year['2025']),
                            ('owner_id','student2'),('year',2025),('sha256','0'*64),('archived_at','bad')]:
                proof.write_text(json.dumps({**good,key:bad}))
                assert not completed(s),key
            proof.write_text(json.dumps(good))
            assert completed(s) and completed(teacher), 'Expected matching final receipt'
            assert not completed(other)
            pending=by_year['2025']
            (folder/(pending+'.json')).write_text(json.dumps(dict(good,submission_id=pending,year=2025,
                                                  sha256=hashlib.sha256(b'2025').hexdigest())))
            assert '已归档' not in page(teacher,'2025')
            proof.unlink()
            assert not completed(s)
            proof.write_text(json.dumps(good))
            print('PASS isolated final receipt and pending separation')
        c.occ('group:removeuser',hashlib.sha256(b'1_0_/lab-students').hexdigest(),'student1')
        revoked=s.get(path,timeout=15)
        leaked='同名论文' in revoked.text
        print('Revoked student still sees submissions:',leaked)
        (receive/chosen).rename(c.root/'watcher-consumed')
        teacher.post(path+'confirm/'+chosen,data={'requesttoken':token(html)},timeout=15)
        again=(receive/chosen).exists()
        print('Requeued after watcher consumed delivery:',again)
        assert not leaked and not again
    finally:
        log=c.instance/'data/nextcloud.log'
        if log.exists():
            for line in log.read_text().splitlines()[-15:]:
                e=json.loads(line).get('exception',{})
                if e: print(str(e.get('Message',''))[:150])
        c.cleanup()

if __name__=='__main__':
    main('--recovery' in sys.argv, '--receipts' in sys.argv)
