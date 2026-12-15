import hashlib, json, re, shutil, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests
central=Path('/home/jay1an/coder/development')
sys.path.insert(0,str(central/'deploy/platform/nextcloud/library'))
from integration_test import Case

def main():
 c=Case(str(central/'target/review-r45.Q8MXYK2w'))
 try:
  c.setup(); shutil.copytree('deploy/coder-candidate/r45/thesis/lab_papers',c.instance/'nextcloud/apps/lab_papers'); c.occ('app:enable','lab_papers'); c.occ('app:disable','firstrunwizard')
  sg=hashlib.sha256(b'1_0_/lab-students').hexdigest(); tg=hashlib.sha256(b'1_0_/lab-teachers').hexdigest()
  for g in (sg,tg): c.occ('group:add',g)
  for u in ('student1','student2'): c.occ('group:adduser',sg,u)
  c.occ('group:adduser',tg,'admin')
  def login(u,p):
   s=requests.Session(); s.trust_env=False; s.headers['Origin']=c.base
   r=s.get(c.base+'/login',timeout=15); tok=re.search('data-requesttoken="([^"]+)"',r.text)[1]
   s.post(c.base+'/login',data={'user':u,'password':p,'requesttoken':tok},headers={'requesttoken':tok},timeout=20)
   return s
  s1=login('student1','Tmp-Student1-9x'); s2=login('student2','Tmp-Student2-9x'); t=login('admin','R45-Library-Temp-9x')
  base=c.base+'/index.php/apps/lab_papers/'
  def page(s): return s.get(base,timeout=15)
  def token(x): return re.search(r'name="requesttoken" value="([^"]+)"',x).group(1)
  def submit(title,year='2025',pub='会议 A',doi='10.1/test',body=b'BODY'):
   r=page(s1); r=s1.post(base+'submit',data={'title':title,'year':year,'body':'正文BODY','publication':pub,'doi':doi,'requesttoken':token(r.text)},files={'attachment':('论文 #1.pdf',body)},timeout=20)
   assert r.status_code==200 and '提交成功' in r.text,(r.status_code,r.text[:200])
  submit('并发论文'); h=page(s1).text; pid=sorted(set(re.findall(r'/file/([a-f0-9]{24})',h)))[0]
  # direct unauthorized download and missing auth
  assert s1.get(base+'file/'+pid,timeout=15).status_code==200
  assert s2.get(base+'file/'+pid,timeout=15).status_code==403
  # teacher revoke: real-time authorization
  c.occ('group:removeuser',tg,'admin'); r=t.get(base,timeout=15); assert r.status_code==403,r.status_code
  c.occ('group:adduser',tg,'admin')
  # receive failure (archive-receive path is a file), no partial
  recv=c.instance/'data/lab_papers/archive-receive'; recv.parent.mkdir(parents=True,exist_ok=True); recv.write_text('block')
  th=page(t).text; action=c.base+re.search(r'action="([^"]+/confirm/'+pid+r')"',th).group(1)
  r=t.post(action,data={'requesttoken':token(th)},timeout=15); assert r.status_code==503,r.status_code
  recv.unlink(); assert not (recv/pid).exists()
  # concurrent confirmations after recovery
  th=page(t).text
  with ThreadPoolExecutor(max_workers=2) as ex:
   rs=list(ex.map(lambda _: t.post(action,data={'requesttoken':token(page(t).text)},timeout=15), range(2)))
  assert all(r.status_code==200 for r in rs),[r.status_code for r in rs]
  assert (recv/pid).is_dir()
  m=json.loads((recv/pid/'MANIFEST.json').read_text())
  assert m['title']=='并发论文' and str(m['year'])=='2025' and m['body']=='正文BODY' and m['publication']=='会议 A' and m['doi']=='10.1/test'
  # second paper same title is independent; only one delivery
  submit('并发论文')
  ids=sorted(set(re.findall(r'/confirm/([a-f0-9]{24})',page(t).text)))
  assert len(ids)==1, ids
  assert page(t).text.count('并发论文')>=2
  # Pending recovery: complete valid batch recovers to queued; wrong id/owner rejected.
  submit('恢复论文','2025',pub='期刊 B',doi='10.2/rec')
  pendings=sorted(set(re.findall(r'/confirm/([a-f0-9]{24})',page(t).text)))
  rid=pendings[0]
  rootp=c.instance/'data/lab_papers'; rec=c.instance/'data/lab_papers/archive-receive'; md=json.loads((rootp/'papers'/(rid+'.json')).read_text())
  rec.mkdir(parents=True,exist_ok=True); d=rec/rid; d.mkdir(); (d/md['attachment']).write_bytes(b'BODY')
  good={'submission_id':rid,'owner_id':md['owner_id'],'title':md['title'],'year':md['year'],'body':md['body'],'publication':md['publication'],'doi':md['doi'],'files':[{'name':md['attachment'],'sha256':md['sha256']}],'archived_by':'original-teacher','state':'QUEUED_FOR_WATCHER','immutable_submission':False}
  for field,val in [('submission_id','wrong-id'),('owner_id','wrong-owner')]:
   bad=dict(good); bad[field]=val; (d/'MANIFEST.json').write_text(json.dumps(bad)); th=page(t).text
   r=t.post(c.base+re.search(r'action="([^"]+/confirm/'+rid+r')"',th).group(1),data={'requesttoken':token(th)},timeout=15)
   assert r.status_code==409 and json.loads((rootp/'papers'/(rid+'.json')).read_text())['state']=='PENDING'
  (d/'MANIFEST.json').write_text(json.dumps(good)); th=page(t).text
  r=t.post(c.base+re.search(r'action="([^"]+/confirm/'+rid+r')"',th).group(1),data={'requesttoken':token(th)},timeout=15)
  assert r.status_code==200 and '幂等' in r.text or r.status_code==200
  assert json.loads((rootp/'papers'/(rid+'.json')).read_text())['state']=='QUEUED_FOR_WATCHER'
  assert json.loads((rootp/'papers'/(rid+'.json')).read_text()).get('archived_by')=='original-teacher'
  # Receipt display: only queued records, configured absolute root, strict JSON.
  folder=c.root/'receipts'; folder.mkdir(); c.occ('config:app:set','lab_papers','receipt_root','--value='+str(folder))
  meta=json.loads((rootp/'papers'/(pid+'.json')).read_text())
  import datetime
  good={'version':1,'state':'ARCHIVED','submission_id':pid,'owner_id':meta['owner_id'],'year':meta['year'],'sha256':meta['sha256'],'archived_at':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
  proof=folder/(pid+'.json'); proof.write_text(json.dumps(good))
  assert '已归档' in page(s1).text and '已归档' in page(t).text
  for content in ('{', json.dumps(good)+' ' * 20000, json.dumps(dict(good,owner_id='student2'))):
   proof.write_text(content); h=page(s1).text
   assert '已归档' not in h and ('待核实' in h or content=='{'), content[:20]
  other=folder/'other.json'; other.write_text(json.dumps(good)); proof.unlink(); proof.symlink_to(other)
  h=page(s1).text; assert '已归档' not in h and '待核实' in h
  proof.unlink(); proof.write_text(json.dumps(good)); proof.unlink()
  assert '已归档' not in page(s1).text
  c.occ('group:removeuser',sg,'student1'); r=s1.get(base,timeout=15)
  assert r.status_code==403 and '已归档' not in r.text
  print('lab_papers HTTP security/state PASS')
 finally: c.cleanup()
if __name__=='__main__': main()
