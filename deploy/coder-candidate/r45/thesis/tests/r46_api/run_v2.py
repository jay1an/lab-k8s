import hashlib, json, os, re, shutil, subprocess, sys
from pathlib import Path
import requests
central=Path('/home/jay1an/coder/development')
sys.path.insert(0,str(central/'deploy/platform/nextcloud/library'))
from integration_test import Case
from datetime import datetime, timezone

def main():
 c=Case(str(central/'target/review-r45.Q8MXYK2w'))
 try:
  c.setup()
  app=c.instance/'nextcloud/apps/lab_papers'; shutil.copytree('deploy/coder-candidate/r45/thesis/lab_papers',app)
  (app/'lib/Identity').mkdir(parents=True,exist_ok=True); shutil.copy('deploy/coder-candidate/r45/thesis/tests/r46_api/w3_stub/Directory.php',app/'lib/Identity/Directory.php')
  shutil.copy('deploy/coder-candidate/r45/thesis/tests/r46_api/w4_template/workspace.php',app/'templates/workspace.php')
  c.occ('app:enable','lab_papers'); c.occ('app:disable','firstrunwizard')
  # extra teacher identities for the W3 test double
  for u,pw in [('advisor1','Tmp-Advisor1-9x'),('advisor2','Tmp-Advisor2-9x')]:
   env=dict(os.environ,OC_PASS=pw)
   subprocess.run([str(c.instance/'php'),str(c.instance/'nextcloud'/'occ'),'user:add','--password-from-env',u],cwd=c.instance,env=env,check=True,stdout=subprocess.DEVNULL)
  v2=c.root/'v2'; queue=c.root/'v2queue'; receipts=c.root/'v2receipts'
  for d in (v2,queue,receipts): d.mkdir(parents=True,exist_ok=True)
  for k,v in [('v2_root',v2),('v2_queue_root',queue),('v2_receipt_root',receipts),('v2_failure_root',(c.root/'v2failures'))]: c.occ('config:app:set','lab_papers',k,'--value='+str(v))
  c.occ('config:app:set','lab_papers','v2_enabled','--value=1')
  def login(u,pw):
   s=requests.Session(); s.trust_env=False; s.headers['Origin']=c.base
   r=s.get(c.base+'/login',timeout=15); tok=re.search('data-requesttoken="([^"]+)"',r.text)[1]
   s.post(c.base+'/login',data={'user':u,'password':pw,'requesttoken':tok},headers={'requesttoken':tok},timeout=20)
   return s
  s1=login('student1','Tmp-Student1-9x'); s2=login('student2','Tmp-Student2-9x'); admin=login('admin','R45-Library-Temp-9x'); a1=login('advisor1','Tmp-Advisor1-9x'); a2=login('advisor2','Tmp-Advisor2-9x')
  c.occ('config:app:set','lab_papers','v2_enabled','--value=0'); assert s1.get(c.base+'/index.php/apps/lab_papers/api/v2/me',timeout=15).status_code==503
  c.occ('config:app:set','lab_papers','v2_enabled','--value=1')
  base=c.base+'/index.php/apps/lab_papers'; api=base+'/api/v2'
  def token(s):
   r=s.get(base+'/',timeout=15); m=re.search(r'name="requesttoken" value="([^"]+)"',r.text); assert m, (r.status_code,r.text[-1200:]); return m.group(1)
  def post(s,path,data=None,headers=None):
   h={'requesttoken':token(s)}; h.update(headers or {})
   if isinstance(data,dict): data=dict(data, requesttoken=h['requesttoken'])
   return s.post(api+path,data=data,headers=h,timeout=20)
  def get(s,path,params=None): return s.get(api+path,params=params,timeout=20)
  # me
  r=get(s1,'/me'); assert r.status_code==200 and r.json()['data']['profile']['student'] and set(['create','review','manage','directory','export'])<=set(r.json()['data']['capabilities']),r.text
  # create with advisor
  r=post(s1,'/papers',{'title':'论文一','authors[]':'学生一','advisor':'advisor1','missingReasons[]':['数据：理论研究未采集数据','代码：纯理论推导']}); assert r.status_code==201,r.text; pid=r.json()['data']['id']; ver=r.json()['data']['version']
  # chunked upload with resume
  content=b'first-version'; sha=hashlib.sha256(content).hexdigest()
  r=post(s1,f'/papers/{pid}/files/init',{'path':'01-论文材料/论文 #1.pdf','size':len(content),'sha256':sha}); assert r.status_code==200,r.text; j=r.json()['data']; upload=j['uploadId']; assert j['offset']==0
  r2=post(s1,f'/papers/{pid}/files/init',{'path':'01-论文材料/论文 #1.pdf','size':len(content),'sha256':sha}); assert r2.json()['data']['uploadId']==upload
  rr=s1.post(api+f'/papers/{pid}/files/chunk?uploadId={upload}&offset=0',data=content,headers={'requesttoken':token(s1),'Content-Type':'application/octet-stream'},timeout=20); assert rr.status_code==200 and rr.json()['data']['offset']==len(content),rr.text
  r=post(s1,f'/papers/{pid}/files/complete',{'uploadId':upload}); assert r.status_code==200,r.text
  r=get(s1,f'/papers/{pid}'); rev=r.json()['data']['revision']; assert r.json()['data']['files']
  # download own and forbidden for student2
  fid=next(f['fileId'] for f in r.json()['data']['files'] if not f['isDir'])
  assert s1.get(api+f'/papers/{pid}/download',params={'fileId':fid},timeout=15).content==content
  assert s2.get(api+f'/papers/{pid}',timeout=15).status_code==403
  # submit, return with reason, revise, submit again
  r=post(s1,f'/papers/{pid}/submit',{'revision':rev}); assert r.status_code==200 and r.json()['data']['state']=='review',r.text
  before=get(s1,f'/papers/{pid}').json()['data']; assert 'withdraw' in before['actions']
  assert s2.post(api+f'/papers/{pid}/withdraw',data={'revision':before['revision'],'requesttoken':token(s2)},timeout=15).status_code==403
  r=post(s1,f'/papers/{pid}/withdraw',{'revision':before['revision']}); assert r.status_code==200 and r.json()['data']['state']=='draft' and r.json()['data']['revision']==before['revision']+1,r.text
  after=r.json()['data']; assert after['files']==before['files'] and after['version']==before['version'] and after['number']==before['number'] and after['advisor']==before['advisor'],after
  assert after['history'][-1]['action']=='withdraw' and after['history'][-1]['actor']['uid']=='student1' and after['history'][-1]['at']
  r=post(s1,f'/papers/{pid}/withdraw',{'revision':after['revision']}); assert r.status_code==409,r.text
  r=post(admin,f'/papers/{pid}/approve',{'revision':before['revision']}); assert r.status_code==409,r.text
  r=post(a1,f'/papers/{pid}/approve',{'revision':after['revision']}); assert r.status_code==409,r.text
  assert a1.get(api+f'/papers/{pid}',timeout=15).status_code==403
  assert a1.get(api+f'/papers/{pid}/download',params={'fileId':fid},timeout=15).status_code==403
  r=post(s1,f'/papers/{pid}/save',{'revision':after['revision'],'notes':'撤回后补充'}); assert r.status_code==200 and r.json()['data']['state']=='draft',r.text; after=r.json()['data']
  r=post(s1,f'/papers/{pid}/submit',{'revision':after['revision']}); assert r.status_code==200 and r.json()['data']['state']=='review',r.text
  r=post(admin,f'/papers/{pid}/return',{'revision':r.json()['data']['revision'],'reason':'请补充材料'}); assert r.status_code==200 and r.json()['data']['state']=='returned' and r.json()['data']['notifications'],r.text
  assert post(s1,f'/papers/{pid}/withdraw',{'revision':r.json()['data']['revision']}).status_code==409
  r=post(s1,f'/papers/{pid}/revise',{'revision':r.json()['data']['revision']}); assert r.status_code==200 and r.json()['data']['version']==2 and r.json()['data']['state']=='draft',r.text
  rev=r.json()['data']['revision']
  r=post(s1,f'/papers/{pid}/submit',{'revision':rev}); assert r.json()['data']['state']=='review',r.text
  rev=r.json()['data']['revision']; r=post(admin,f'/papers/{pid}/approve',{'revision':rev}); assert r.status_code==200 and r.json()['data']['state']=='queued' and r.json()['data']['number'],r.text
  number=r.json()['data']['number']; ver=r.json()['data']['version']
  qrev=r.json()['data']['revision']; assert post(s1,f'/papers/{pid}/withdraw',{'revision':qrev}).status_code==409
  assert post(s1,f'/papers/{pid}/save',{'revision':qrev,'title':'x'}).status_code==409
  assert post(s1,f'/papers/{pid}/files/init',{'path':'01-论文材料/x.pdf','size':1,'sha256':''}).status_code==403
  # idempotent repeat confirmation
  r=post(admin,f'/papers/{pid}/approve',{'revision':r.json()['data']['revision']}); assert r.status_code==200 and r.json()['data']['state']=='queued',r.text
  q=queue/pid/f'v{ver}'; manifest=json.loads((q/'manifest.json').read_text()); assert manifest['schema']==2 and manifest['number']==number and manifest['files'] and (q/'READY').read_text().strip()==hashlib.sha256((q/'manifest.json').read_bytes()).hexdigest()
  faildir=c.root/'v2failures'/pid; faildir.mkdir(parents=True,exist_ok=True); failfile=faildir/f'v{ver}.json'; failfile.write_text(json.dumps({'schema':2,'paperId':pid,'version':ver,'manifestSha256':hashlib.sha256((q/'manifest.json').read_bytes()).hexdigest(),'status':'failed','reason':'模拟失败','at':''+datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f+00:00')})); import os as _o,time as _t; _o.utime(failfile,(_t.time()+2,_t.time()+2)); r=get(s1,f'/papers/{pid}'); assert r.json()['data']['state']=='failed',r.text; frev=r.json()['data']['revision']; assert post(s1,f'/papers/{pid}/withdraw',{'revision':frev}).status_code==409; assert post(s1,f'/papers/{pid}/save',{'revision':frev,'title':'x'}).status_code==409; listfail=get(admin,'/papers',params={'scope':'review','limit':100}).json()['data']; assert any(x['id']==pid for x in listfail['items']),listfail; r=post(admin,f'/papers/{pid}/approve',{'revision':r.json()['data']['revision']}); assert r.status_code==200 and r.json()['data']['state']=='failed' and r.json()['data']['number']==number,r.text; failfile.unlink()
  # Real W1 (361658d8) consumer creates the receipt.
  import io, tarfile
  w1=c.root/'w1src'; w1.mkdir()
  blob=subprocess.check_output(['git','-C',str(central),'archive','361658d8','deploy/platform/nextcloud/paper_archive'])
  with tarfile.open(fileobj=io.BytesIO(blob)) as tf: tf.extractall(w1)
  archive=c.root/'w1archive'; archive.mkdir()
  cli=w1/'deploy/platform/nextcloud/paper_archive/cli.py'
  rr=subprocess.run([sys.executable,'-IB',str(cli),'--archive-root',str(archive),'--queue-root',str(queue),'--cycle'],capture_output=True,text=True)
  assert rr.returncode==0,(rr.stdout,rr.stderr)
  c.occ('config:app:set','lab_papers','v2_receipt_root','--value='+str(archive/'receipts'))
  rec=archive/'receipts'/pid; rfile=rec/f'v{ver}.json'; assert rfile.is_file(),rr.stdout
  good=json.loads(rfile.read_text()); r=get(s1,f'/papers/{pid}'); assert r.json()['data']['state']=='archived' and r.json()['data']['archivedAt'],r.text; arev=r.json()['data']['revision']; assert post(s1,f'/papers/{pid}/withdraw',{'revision':arev}).status_code==409; assert post(s1,f'/papers/{pid}/save',{'revision':arev,'title':'x'}).status_code==409
  import os as _os; _os.chmod(rfile,0o600)
  bad=dict(good); bad['manifestSha256']='0'*64; rfile.write_text(json.dumps(bad)); r=get(s1,f'/papers/{pid}'); assert r.json()['data']['state']=='queued',r.text
  rfile.write_text(json.dumps(good)); rr=get(s1,f'/papers/{pid}').json()['data']; assert 'revise' in rr['actions']
  r=post(s1,f'/papers/{pid}/revise',{'revision':rr['revision']}); assert r.status_code==200 and r.json()['data']['version']==3 and r.json()['data']['number']==number,r.text
  # second paper: reassign to advisor2, and admin export
  r=post(s1,'/papers',{'title':'论文二','authors[]':'学生一','advisorUid':'advisor1'}); pid2=r.json()['data']['id']; rev2=r.json()['data']['revision']
  r=post(admin,f'/papers/{pid2}/reassign',{'revision':rev2,'advisorUid':'advisor2','reason':'更换导师'}); assert r.status_code==200 and r.json()['data']['advisor']['uid']=='advisor2',r.text
  assert get(a2,f'/papers/{pid2}').status_code==403 and get(a1,f'/papers/{pid2}').status_code==403
  for _t in ('ledger','audit','files'):
   r=get(admin,'/export',params={'type':_t}); assert r.status_code==200 and 'spreadsheetml' in r.headers.get('Content-Type','') and r.content.startswith(b'PK')
  import io,zipfile; assert 'xl/worksheets/sheet1.xml' in zipfile.ZipFile(io.BytesIO(r.content)).namelist()
  r=get(admin,'/export',params={'paperId':pid2}); assert r.status_code==200 and r.content.startswith(b'PK'),r.text
  r=post(admin,'/exports',{}); assert r.status_code==202 and r.json()['data']['id']
  eid=r.json()['data']['id']; assert get(admin,f'/exports/{eid}').status_code==200
  dl=get(admin,f'/exports/{eid}/download'); assert dl.status_code==200 and dl.content.startswith(b'PK'),dl.text
  c.occ('config:app:set','lab_papers','v2_archive_root','--value='+str(archive))
  c.occ('config:app:set','lab_papers','v2_bundle_w1_source','--value='+str(w1))
  c.occ('config:app:set','lab_papers','v2_bundle_command','--value='+sys.executable+' -IB '+str(Path.cwd()/'deploy/coder-candidate/r45/thesis/tests/r46_api/bundle_export.py'))
  import time
  r=post(admin,'/exports',{'type':'bundle','items':json.dumps([{'paperId':pid,'version':ver}])}); assert r.status_code==202,r.text; bid=r.json()['data']['id']
  st=None
  for _ in range(60):
   st=get(admin,f'/exports/{bid}').json()['data']
   if st['state'] in ('done','failed'): break
   time.sleep(.5)
  assert st['state']=='done',st
  bd=get(admin,f'/exports/{bid}/download'); assert bd.status_code==200 and bd.content.startswith(b'PK'),bd.text
  import io,zipfile as _z; names=_z.ZipFile(io.BytesIO(bd.content)).namelist(); assert 'export-manifest.json' in names,names
  # Year/filter/search and 101+ pagination.
  r=post(s1,'/papers',{'title':'山研究','authors[]':['张三','李四'],'advisor':'advisor1','publicationStatus':'published','publishedAt':'2024-07-01','missingReasons[]':['数据：理论研究未采集数据','代码：纯理论推导']}); assert r.status_code==201,r.text; yp=r.json()['data']['id']; assert r.json()['data']['year']==2024,r.text
  r=post(s1,'/papers',{'title':'未发表','authors[]':['王五'],'advisor':'advisor1','publicationStatus':'planned','publishedAt':'2024-07-01','missingReasons[]':['数据：理论研究未采集数据','代码：纯理论推导']}); np=r.json()['data']['id']; assert r.json()['data']['year'] is None,r.text
  yitems=get(s1,'/papers',params={'scope':'mine','year':'2024','limit':200}).json()['data']['items']; assert any(x['id']==yp for x in yitems) and not any(x['id']==np for x in yitems)
  assert all(x['id']!=np for x in get(s1,'/papers',params={'scope':'mine','publicationStatus':'published','limit':200}).json()['data']['items'])
  assert any(x['id']==yp for x in get(s1,'/papers',params={'scope':'mine','search':'李四','title':'不存在','limit':200}).json()['data']['items'])
  assert any(x['id']==yp for x in get(s1,'/papers',params={'scope':'mine','workflow':'draft','limit':200}).json()['data']['items'])
  r=get(admin,'/export',params={'type':'ledger','year':'2024'}); assert r.status_code==200 and r.content.startswith(b'PK')
  import io,zipfile; xml=zipfile.ZipFile(io.BytesIO(r.content)).read('xl/worksheets/sheet1.xml').decode(); assert '2024' in xml
  for i in range(102):
   rr=post(s1,'/papers',{'title':'分页%03d'%i,'authors[]':'学生一','advisor':'advisor1','missingReasons[]':['数据：理论研究未采集数据','代码：纯理论推导']}); assert rr.status_code==201,rr.text
  seen=[]; cursor=None
  while True:
   params={'scope':'mine','limit':1}
   if cursor: params['cursor']=cursor
   d=get(s1,'/papers',params=params).json()['data']; seen.extend(x['id'] for x in d['items']); cursor=d.get('nextCursor')
   if not cursor: break
  assert len(seen)==len(set(seen)) and len(seen)>=102,d['total']
  print('R46 year/filter/search/pagination PASS',len(seen),d['total'])
  # 101 MiB non-repeating, >8-digit offsets, last partial chunk, retry/out-of-order, digest.
  r=post(s1,'/papers',{'title':'大文件','authors[]':'学生一','advisor':'advisor1','missingReasons[]':['数据：理论研究未采集数据','代码：纯理论推导']}); assert r.status_code==201,r.text; lpid=r.json()['data']['id']
  total=101*1048576-12345
  def chunk_for(i,size):
   seed=hashlib.sha256(('chunk-%d'%i).encode()).digest(); b=bytearray(seed*(size//32+1)); return bytes(b[:size])
  ltok=token(s1); sha=hashlib.sha256(); left=total; off=0; n=0
  r=post(s1,f'/papers/{lpid}/files/init',{'path':'01-论文材料/large.bin','size':total,'sha256':''}); assert r.status_code==200,r.text; up=r.json()['data']['uploadId']
  c0=chunk_for(0,min(1048576,left)); rr=s1.post(api+f'/papers/{lpid}/files/chunk?uploadId={up}&offset=1048576',data=c0,headers={'requesttoken':ltok},timeout=30); assert rr.status_code==409,rr.text
  while left>0:
   sz=min(1048576,left); data=chunk_for(n,sz); rr=s1.post(api+f'/papers/{lpid}/files/chunk?uploadId={up}&offset={off}',data=data,headers={'requesttoken':ltok},timeout=30); assert rr.status_code==200,(n,rr.text)
   sha.update(data); off+=sz; left-=sz; n+=1
  r=post(s1,f'/papers/{lpid}/files/complete',{'uploadId':up}); assert r.status_code==200,r.text; entry=r.json()['data']; assert entry['size']==total and entry['sha256']==sha.hexdigest(),entry
  dl=s1.get(api+f'/papers/{lpid}/download',params={'fileId':entry['fileId']},timeout=120); assert dl.status_code==200 and hashlib.sha256(dl.content).hexdigest()==sha.hexdigest(),dl.status_code
  rev=s1.get(api+f'/papers/{lpid}',timeout=15).json()['data']['revision']; r=post(s1,f'/papers/{lpid}/submit',{'revision':rev}); assert r.status_code==200,r.text
  print('R46 v2 API PASS (chunk/resume/submit/return/revise/reassign/approve/queue/receipt/export)')
 finally: c.cleanup()
if __name__=='__main__': main()
