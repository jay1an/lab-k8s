"""Run from W1 checkout. Isolated Chromium page upload and publication."""
import json
import os
import runpy
from pathlib import Path
import shutil
import subprocess
import sys
import time

central=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(Path.cwd()/'deploy/platform/nextcloud/library'))
import app_integration_test as app

JS=r"""
const {chromium}=require(process.argv[1]);
(async()=>{
 const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
 const browser=await chromium.launch({executablePath:'/tmp/chromium',args:['--disable-dev-shm-usage']});
 try {
  const page=await browser.newPage();
  await page.context().addCookies(input.cookies);
  page.on('pageerror',e=>console.log('page error',e.message.slice(0,120)));
  page.on('response',r=>{if(r.url().includes('lab_library/api')||r.url().includes('/remote.php/dav/')) console.log(r.request().method(),new URL(r.url()).pathname,r.status())});
  await page.goto(input.base+'/index.php/apps/lab_library/datasets',{waitUntil:'domcontentloaded'});
  await page.waitForTimeout(1500);
  const initial=await page.locator('#lab-library-status').innerText({timeout:5000});
  console.log('start',initial);
  const [chooser]=await Promise.all([page.waitForEvent('filechooser',{timeout:9000}),
    page.locator('#lab-library-upload').click({timeout:8000})]);
  await chooser.setFiles({name:'browser.txt',mimeType:'text/plain',buffer:Buffer.from('browser')});
  try {await page.locator('#lab-library-results').getByText(/已发布/).first().waitFor({timeout:30000});}
  finally {console.log('end',await page.locator('#lab-library-status').innerText());}
  await page.waitForTimeout(1200);
  if (initial.includes('失败') || !await page.locator('#lab-library-list').getByText('browser.txt').count()) throw Error('directory listing failed');
 } finally {await browser.close()}
})().catch(e=>{console.log(String(e).slice(0,680));process.exitCode=1})
"""


def main():
    c=app.Case(str(central/'target/review-r45.Q8MXYK2w'))
    try:
        c.setup()
        (c.nas/'.staging').mkdir()
        shutil.copytree(app.HERE/'app', c.instance/'nextcloud/apps/lab_library')
        c.occ('app:enable','lab_library')
        c.occ('app:disable','firstrunwizard')
        st=c.root/'app-staging'
        for sub in ('files','jobs','chunks'): (st/sub).mkdir(parents=True)
        for k,v in [('staging_root',str(st)),('student_group','lab-students'),('chunk_size','5242880')]:
            c.occ('config:app:set','lab_library',k,'--value='+v)
        s,_=app.login(c,'student1','Tmp-Student1-9x')
        payload=dict(base=c.base,cookies=[dict(name=k.name,value=k.value,url=c.base) for k in s.cookies])
        proc=subprocess.Popen([str(central.parent/'tools/bin/node'),'-e',JS,str(central/'target/sso-browser.VJsZ5H3b/node_modules/playwright-core')],stdin=subprocess.PIPE,text=True)
        proc.stdin.write(json.dumps(payload))
        proc.stdin.close()
        try:
            for _ in range(60):
                if proc.poll() is not None: break
                if any(json.loads(p.read_text())['status']=='ready' for p in (st/'jobs').glob('*.json')):
                    if '--operator' in sys.argv:
                        op=runpy.run_path(str(central/'scripts/operations/nextcloud-library-auto.py'))
                        state=c.root/'local-state'
                        state.mkdir()
                        for part in [st,*[st/k for k in ['jobs','files','chunks']]]: part.chmod(0o700)
                        op['direct_jobs'].__globals__.update(STATE=state, NAS=c.nas, STAGE=c.nas/'.staging', WORKER_UID=os.geteuid())
                        pub=runpy.run_path(str(app.HERE/'publisher.py'))['Publisher']
                        op['direct_jobs'](['student1'],pub,st)
                        assert (state/'refresh').is_file()
                        c.occ('files:scan','--path=student1/files/datasets')
                    else:
                        app.run_publisher(c,st)
                    break
                time.sleep(.5)
            assert proc.wait(timeout=40)==0
            assert (c.nas/'datasets/browser.txt').read_bytes()==b'browser'
            print('PASS Chromium public upload')
        finally:
            if proc.poll() is None: proc.terminate(); proc.wait()
    finally:
        c.cleanup()


if __name__=='__main__': main()
