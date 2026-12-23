#!/usr/bin/env python3
"""Optional Chromium check for Files link/path, authenticated download and conflict retry."""
import json, os, pathlib, shutil, subprocess, sys, threading, time, uuid
import app_integration_test as app

NODE_MODULE="/home/jay1an/coder/development/target/sso-browser.VJsZ5H3b/node_modules/playwright-core"
NODE="/home/jay1an/coder/tools/bin/node"
JS=r"""
const {chromium}=require(process.argv[1]);
const fs=require('fs');
(async()=>{
 const input=JSON.parse(fs.readFileSync(0,'utf8'));
 const browser=await chromium.launch({executablePath:'/tmp/chromium',args:['--disable-dev-shm-usage']});
 try {
  const page=await browser.newPage(); await page.context().addCookies(input.cookies);
  page.on('pageerror',e=>console.log('page error',e.message.slice(0,160)));
  page.on('response',r=>{if(r.url().includes('/remote.php/dav/')||r.url().includes('/apps/lab_library/')) console.log('R',r.request().method(),new URL(r.url()).pathname,r.status());});
  await page.goto(input.base+'/index.php/apps/files/?dir=/datasets/sub',{waitUntil:'domcontentloaded'});
  await page.waitForSelector('#lab-library-files-link',{timeout:15000});
  const datasetsHref=await page.getAttribute('#lab-library-files-link','href');
  await page.goto(input.base+'/index.php/apps/files/?dir=/models',{waitUntil:'domcontentloaded'});
  await page.waitForTimeout(1200);
  const modelsHref=await page.getAttribute('#lab-library-files-link','href');
  await page.goto(input.base+'/index.php/apps/files/?dir=/',{waitUntil:'domcontentloaded'});
  await page.waitForTimeout(1200);
  const privateLinkCount=await page.locator('#lab-library-files-link').count();
  await page.goto(input.base+'/index.php/apps/lab_library/datasets?path=sub',{waitUntil:'domcontentloaded'});
  await page.waitForTimeout(1200);
  const row=page.locator('#lab-library-list tr').filter({hasText:'download.txt'});
  await row.waitFor({timeout:10000});
  console.log('rows',await page.locator('#lab-library-list tr').count());
  const dlPromise=page.waitForEvent('download',{timeout:8000}).catch(e=>null);
  await page.evaluate(() => {
    const row = [...document.querySelectorAll('#lab-library-list tr')].find((tr) => tr.textContent.includes('download.txt'));
    row.querySelector('a[download]').click();
  });
  const download=await dlPromise;
  console.log('downloadEvent',!!download,'url',page.url());
  if (download) await download.saveAs(input.downloadPath); else await page.waitForTimeout(1500);
  const ctx2=await browser.newContext(); await ctx2.addCookies(input.cookies);
  const page2=await ctx2.newPage();
  page2.on('pageerror',e=>console.log('page2 error',e.message.slice(0,200)));
  await page2.goto(input.base+'/index.php/apps/lab_library/datasets',{waitUntil:'domcontentloaded'});
  await page2.waitForSelector('#lab-library-upload');
  await page2.waitForTimeout(1500);
  const [chooser]=await Promise.all([page2.waitForEvent('filechooser',{timeout:12000}), page2.locator('#lab-library-upload').click({force:true})]);
  await chooser.setFiles({name:'conflict.txt',mimeType:'text/plain',buffer:Buffer.from('browser-conflict')});
  await page2.locator('#lab-library-results').getByText(/同名冲突/).first().waitFor({timeout:30000});
  const before=await page2.locator('#lab-library-results').innerText();
  await page2.locator('#lab-library-results').getByRole('button',{name:'重试',exact:true}).click();
  await page.waitForTimeout(3500);
  const after=await page2.locator('#lab-library-results').innerText();
  const retryButtons=await page2.locator('#lab-library-results button').count();
  console.log(JSON.stringify({datasetsHref,modelsHref,privateLinkCount,downloadBytes:fs.statSync(input.downloadPath).size,before,after,retryButtons}));
 } finally {await browser.close();}
})().catch(e=>{console.log('ERR '+String(e).slice(0,500));process.exitCode=1});
"""

def main():
    c=app.Case("/home/jay1an/coder/development/target/review-r45.Q8MXYK2w")
    try:
        c.setup(); (c.nas/".staging").mkdir()
        shutil.copytree(app.HERE/"app", c.instance/"nextcloud/apps/lab_library")
        c.occ("app:enable","lab_library")
        c.occ("app:disable","firstrunwizard")
        st=c.root/"app-staging"
        for sub in ("files","jobs","chunks"): (st/sub).mkdir(parents=True)
        for k,v in [("staging_root",str(st)),("student_group","lab-students"),("chunk_size","5242880")]:
            c.occ("config:app:set","lab_library",k,"--value="+v)
        s,token=app.login(c,"student1","Tmp-Student1-9x")
        job,_=app.upload(s,c.base,token,"datasets","sub","download.txt",b"download-bytes",5242880)
        job2,_=app.upload(s,c.base,token,"datasets","","conflict.txt",b"old-public",5242880)
        app.run_publisher(c,st)
        payload={"base":c.base,"cookies":[dict(name=k.name,value=k.value,url=c.base) for k in s.cookies],
                 "downloadPath":str(c.root/"download.bin")}
        stop=threading.Event()
        def worker():
            while not stop.is_set():
                try: app.run_publisher(c,st)
                except Exception: pass
                time.sleep(1)
        thread=threading.Thread(target=worker,daemon=True); thread.start()
        proc=subprocess.Popen([NODE,"-e",JS,NODE_MODULE],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        out,err=proc.communicate(json.dumps(payload),timeout=90)
        stop.set(); thread.join(timeout=10)
        print("node_rc",proc.returncode); print(out); print(err[-500:])
        if proc.returncode!=0: raise SystemExit(1)
        data=json.loads(out.strip().splitlines()[-1])
        got=(c.root/"download.bin").read_bytes() if (c.root/"download.bin").exists() else b""
        print("download_match",got==b"download-bytes")
        if got!=b"download-bytes": raise SystemExit(1)
    finally:
        c.cleanup()

if __name__=="__main__": main()
