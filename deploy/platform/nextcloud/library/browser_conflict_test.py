#!/usr/bin/env python3
import json, pathlib, shutil, subprocess, sys, threading, time
import app_integration_test as app
NODE_MODULE="/home/jay1an/coder/development/target/sso-browser.VJsZ5H3b/node_modules/playwright-core"
NODE="/home/jay1an/coder/tools/bin/node"
JS=r"""
const {chromium}=require(process.argv[1]);
(async()=>{
 const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
 const browser=await chromium.launch({executablePath:'/tmp/chromium',args:['--disable-dev-shm-usage']});
 try{
  const page=await browser.newPage(); await page.context().addCookies(input.cookies);
  page.on('pageerror',e=>console.log('pageerror',e.message.slice(0,200)));
  await page.goto(input.base+'/index.php/apps/lab_library/datasets',{waitUntil:'domcontentloaded'});
  await page.waitForTimeout(1200);
  const [chooser]=await Promise.all([page.waitForEvent('filechooser',{timeout:12000}), page.locator('#lab-library-upload').click()]);
  await chooser.setFiles({name:'conflict.txt',mimeType:'text/plain',buffer:Buffer.from('browser-conflict')});
  await page.locator('#lab-library-results').getByText(/同名冲突/).first().waitFor({timeout:30000});
  const before=await page.locator('#lab-library-results').innerText();
  await page.locator('#lab-library-results').getByRole('button',{name:'重试',exact:true}).click();
  await page.waitForTimeout(3500);
  const after=await page.locator('#lab-library-results').innerText();
  const buttons=await page.locator('#lab-library-results button').count();
  console.log(JSON.stringify({before,after,buttons}));
 }finally{await browser.close();}
})().catch(e=>{console.log('ERR '+String(e).slice(0,500));process.exitCode=1});
"""
def main():
 c=app.Case("/home/jay1an/coder/development/target/review-r45.Q8MXYK2w")
 try:
  c.setup(); (c.nas/".staging").mkdir(); shutil.copytree(app.HERE/"app", c.instance/"nextcloud/apps/lab_library")
  c.occ("app:enable","lab_library")
  c.occ("app:disable","firstrunwizard"); st=c.root/"app-staging"
  for sub in ("files","jobs","chunks"): (st/sub).mkdir(parents=True)
  for k,v in [("staging_root",str(st)),("student_group","lab-students"),("chunk_size","5242880")]: c.occ("config:app:set","lab_library",k,"--value="+v)
  s,token=app.login(c,"student1","Tmp-Student1-9x"); app.upload(s,c.base,token,"datasets","","conflict.txt",b"old-public",5242880); app.run_publisher(c,st)
  payload={"base":c.base,"cookies":[dict(name=k.name,value=k.value,url=c.base) for k in s.cookies]}
  stop=threading.Event()
  def worker():
   while not stop.is_set():
    try: app.run_publisher(c,st)
    except Exception: pass
    time.sleep(1)
  t=threading.Thread(target=worker,daemon=True); t.start()
  proc=subprocess.Popen([NODE,"-e",JS,NODE_MODULE],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
  out,err=proc.communicate(json.dumps(payload),timeout=90); stop.set(); t.join(timeout=5)
  print("node_rc",proc.returncode); print(out); print(err[-300:])
 finally: c.cleanup()
if __name__=="__main__": main()
