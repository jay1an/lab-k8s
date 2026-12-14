import hashlib, json, re, shutil, subprocess, sys
from pathlib import Path
import requests
central=Path('/home/jay1an/coder/development')
sys.path.insert(0,str(central/'deploy/platform/nextcloud/library'))
from integration_test import Case
JS=r'''
const {chromium}=require(process.argv[1]);
(async()=>{
 const x=JSON.parse(require('fs').readFileSync(0,'utf8'));
 const b=await chromium.launch({executablePath:'/tmp/chromium',args:['--disable-dev-shm-usage']});
 async function ctx(cookies){const c=await b.newContext();await c.addCookies(cookies);const p=await c.newPage();return p;}
 try{
  const s=await ctx(x.student); await s.goto(x.base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded'});
  await s.fill('input[name=title]','浏览器论文'); await s.selectOption('select[name=category]','journal');
  await s.setInputFiles('input[name=attachment]',{name:'论文 #1.pdf',mimeType:'application/pdf',buffer:Buffer.from('browser-paper')});
  await s.click('form[action*="/submit"] button'); await s.getByText('提交成功').first().waitFor({timeout:15000});
  if(!(await s.locator('body').innerText()).includes('浏览器论文')) throw Error('student list missing');
  const t=await ctx(x.teacher); await t.goto(x.base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded'});
  const confirm=t.locator('form[action*="/confirm/"] button').first(); await confirm.click();
  await t.getByText('已交付 watcher 队列').first().waitFor({timeout:15000});
  console.log('BROWSER PASS submit+confirm');
 } finally {await b.close()}
})().catch(e=>{console.log(String(e).slice(0,500));process.exitCode=1})
'''
def main():
 c=Case(str(central/'target/review-r45.Q8MXYK2w'))
 try:
  c.setup(); shutil.copytree('deploy/coder-candidate/r45/thesis/lab_papers',c.instance/'nextcloud/apps/lab_papers')
  c.occ('app:enable','lab_papers'); c.occ('app:disable','firstrunwizard')
  sg=hashlib.sha256(b'1_0_/lab-students').hexdigest(); tg=hashlib.sha256(b'1_0_/lab-teachers').hexdigest()
  for g in (sg,tg): c.occ('group:add',g)
  c.occ('group:adduser',sg,'student1'); c.occ('group:adduser',tg,'admin')
  def login(u,p):
   s=requests.Session(); s.trust_env=False; s.headers['Origin']=c.base
   r=s.get(c.base+'/login',timeout=15); tok=re.search('data-requesttoken="([^"]+)"',r.text)[1]
   s.post(c.base+'/login',data={'user':u,'password':p,'requesttoken':tok},headers={'requesttoken':tok},timeout=20)
   return [{'name':k.name,'value':k.value,'url':c.base} for k in s.cookies]
  payload={'base':c.base,'student':login('student1','Tmp-Student1-9x'),'teacher':login('admin','R45-Library-Temp-9x')}
  proc=subprocess.Popen([str(central.parent/'tools/bin/node'),'-e',JS,str(central/'target/sso-browser.VJsZ5H3b/node_modules/playwright-core')],stdin=subprocess.PIPE,text=True)
  proc.stdin.write(json.dumps(payload)); proc.stdin.close()
  rc=proc.wait(timeout=60); assert rc==0
  print('PASS Chromium lab_papers submit/confirm')
 finally: c.cleanup()
if __name__=='__main__': main()
