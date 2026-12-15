import datetime, hashlib, json, re, shutil, subprocess, sys
from pathlib import Path
import requests
central=Path('/home/jay1an/coder/development')
sys.path.insert(0,str(central/'deploy/platform/nextcloud/library'))
from integration_test import Case
JS=r'''
const {chromium}=require(process.argv[1]);
(async()=>{const x=JSON.parse(require('fs').readFileSync(0,'utf8'));const b=await chromium.launch({executablePath:'/tmp/chromium',args:['--disable-dev-shm-usage']});
try{const c=await b.newContext();await c.addCookies(x.teacher);const p=await c.newPage();await p.goto(x.base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded',timeout:20000});
await p.getByText('已归档').first().waitFor({timeout:15000});const t=await p.locator('body').innerText();
if(!t.includes('待教师确认')) throw Error('pending still shown archived or missing');console.log('BROWSER PASS receipt page state');}finally{await b.close()}})().catch(e=>{console.log(String(e).slice(0,300));process.exitCode=1})
'''
def main():
 c=Case(str(central/'target/review-r45.Q8MXYK2w'))
 try:
  c.setup(); shutil.copytree('deploy/coder-candidate/r45/thesis/lab_papers',c.instance/'nextcloud/apps/lab_papers'); c.occ('app:enable','lab_papers'); c.occ('app:disable','firstrunwizard')
  root=c.instance/'data/lab_papers'; (root/'papers').mkdir(parents=True,exist_ok=True); (root/'files').mkdir(parents=True,exist_ok=True)
  recv=c.root/'receipts'; recv.mkdir(); c.occ('config:app:set','lab_papers','receipt_root','--value='+str(recv))
  def rec(pid,state,title):
   (root/'files'/pid).mkdir(); data=b'data'; (root/'files'/pid/'a.pdf').write_bytes(data)
   meta={'id':pid,'owner_id':'student1','title':title,'year':2024,'body':'x','publication':'','doi':'','attachment':'a.pdf','sha256':hashlib.sha256(data).hexdigest(),'bytes':4,'created_at':'2024-01-01T00:00:00Z','state':state}
   (root/'papers'/(pid+'.json')).write_text(json.dumps(meta))
   (recv/(pid+'.json')).write_text(json.dumps({'version':1,'state':'ARCHIVED','submission_id':pid,'owner_id':'student1','year':2024,'sha256':meta['sha256'],'archived_at':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}))
  rec('a1a1a1a1a1a1a1a1a1a1a1a1','QUEUED_FOR_WATCHER','已交付论文')
  rec('b2b2b2b2b2b2b2b2b2b2b2b2','PENDING','待确认论文')
  sg=hashlib.sha256(b'1_0_/lab-students').hexdigest(); tg=hashlib.sha256(b'1_0_/lab-teachers').hexdigest()
  for g in (sg,tg): c.occ('group:add',g)
  c.occ('group:adduser',sg,'student1'); c.occ('group:adduser',tg,'admin')
  s=requests.Session(); s.trust_env=False; s.headers['Origin']=c.base; r=s.get(c.base+'/login',timeout=15); tok=re.search('data-requesttoken="([^"]+)"',r.text)[1]
  s.post(c.base+'/login',data={'user':'admin','password':'R45-Library-Temp-9x','requesttoken':tok},headers={'requesttoken':tok},timeout=20)
  payload={'base':c.base,'teacher':[{'name':k.name,'value':k.value,'url':c.base} for k in s.cookies]}
  proc=subprocess.Popen([str(central.parent/'tools/bin/node'),'-e',JS,str(central/'target/sso-browser.VJsZ5H3b/node_modules/playwright-core')],stdin=subprocess.PIPE,text=True)
  proc.stdin.write(json.dumps(payload)); proc.stdin.close(); assert proc.wait(timeout=60)==0
  print('PASS Chromium receipt status')
 finally: c.cleanup()
if __name__=='__main__': main()
