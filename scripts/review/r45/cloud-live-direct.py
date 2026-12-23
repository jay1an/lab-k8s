"""Live QA with synthetic files only. Keep publication audit records."""
import argparse
import json
import os
from pathlib import Path
import runpy
import socket
import subprocess
import time
import uuid

root = Path(__file__).resolve().parents[3]
qa = runpy.run_path(str(Path(__file__).with_name('cloud-live-publish.py')))
pilot, check = qa['pilot'], qa['check']
JS = r"""
const {chromium}=require(process.argv[1]);
(async()=>{
 const {base,cookies,name,libs}=JSON.parse(require('fs').readFileSync(0,'utf8'));
 const browser=await chromium.launch({executablePath:'/tmp/chromium',args:[
 '--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP cloud.lab.apple1ab.site 192.168.1.205']});
 try {
  const ctx=await browser.newContext({serviceWorkers:'block'});
  await ctx.route('**/*',r=>new URL(r.request().url()).origin===base?r.continue():r.abort());
  await ctx.addCookies(cookies);
  const results=await Promise.allSettled(libs.map(async lib=>{
   const page=await ctx.newPage();
   page.on('response',r=>{if(r.url().includes('lab_library/api/') && !r.ok()) console.log(lib,'API HTTP',r.status())});
   await page.goto(base+'/apps/lab_library/'+lib,{waitUntil:'domcontentloaded'});
   await page.waitForTimeout(2500);
   const modal=page.locator('[role=dialog]:visible').first();
   for(let i=0;i<4 && await modal.count();i++){
    const close=modal.getByRole('button',{name:/^(skip|close|跳过|关闭)$/i}).first();
    if(await close.isVisible()) await close.click();await page.waitForTimeout(900);
   }
   const [chooser]=await Promise.all([page.waitForEvent('filechooser',{timeout:15000}),
      page.locator('#lab-library-upload').click({timeout:9000})]);
   await chooser.setFiles({name,mimeType:'text/plain',buffer:Buffer.from(lib+' '+name+'\n')});
   console.log(lib,'file selected');
   await page.locator('#lab-library-results [data-state="published"]').getByText(name,{exact:true}).waitFor({timeout:140000});
   console.log(lib,'published');
  }));
  for(const r of results) if(r.status==='rejected'){console.log(r.reason.name,String(r.reason).match(/net::[A-Z_]+/)?.[0]||String(r.reason).split(' ')[0]);process.exitCode=1}
 } finally {await browser.close()}
})().catch(()=>{process.exitCode=1})
"""


def main():
    socket.getaddrinfo = pilot['resolve']
    test = json.loads(pilot['ACCOUNT'].read_text())
    check(os.getuid() and test['username'] == pilot['PILOT_NAME'], 'Wrong identity')
    reader = next(a for a,_ in qa['access']['accounts']() if a['username']=='r22b')
    name = 'r45-direct-'+uuid.uuid4().hex+'.txt'
    data = {lib+'/'+name:(lib+' '+name+'\n').encode() for lib in qa['libs']}
    nas = Path('/mnt/nas')
    check(all(not os.path.lexists(nas/p) for p in data), 'Name collision')
    print('Canary', name, flush=True)

    def upload(s, info):
        check(info['id']==pilot['mapped'](1,test['idp_user_id']) and
              set(info['groups'])=={qa['access']['student']}, 'Unexpected user')
        cookies = [dict(name=c.name,value=c.value,url=pilot['NC'],secure=True,httpOnly=c.has_nonstandard_attr('HttpOnly'))
                   for c in s.cookies if c.domain.lstrip('.')=='cloud.lab.apple1ab.site']
        proc = subprocess.run([str(root.parent/'tools/bin/node'),'-e',JS,
                        str(root/'target/sso-browser.VJsZ5H3b/node_modules/playwright-core')],
                       input=json.dumps(dict(base=pilot['NC'],cookies=cookies,name=name,libs=qa['libs'])),
                       text=True,timeout=210,env={k:v for k,v in os.environ.items() if 'proxy' not in k.lower()})
        check(proc.returncode==0,'Browser failed')

    def read(dav):
        try:
            for p,body in data.items():
                result = dav('GET',p)
                check(result.status_code==200 and result.content==body,'Cross-account mismatch')
            print('PASS r22b exact bytes',flush=True)
            qa['check_workspaces'](data)
        finally:
            cleanup()
        for p in data:
            check(dav('GET',p).status_code==404,'Stale DAV entry')
        print('PASS cleaned both targets and checked DAV 404')

    def cleanup():
        for p,body in data.items():
            target = nas/p
            if target.exists():
                check(target.resolve()==target and target.read_bytes()==body,'Mismatch, retained')
                target.unlink()

    try:
        check(pilot['login'](test,1,pilot['NC']+'/apps/user_oidc/code',upload),'Login failed')
        for _ in range(60):
            if subprocess.check_output(['systemctl','show','lab-library-r45.service','-p','ActiveState',
                                        '--value']).strip()==b'inactive':
                break
            time.sleep(1)
        qa['login'](reader,read)
    finally:
        cleanup()


if __name__=='__main__':
    argparse_args = argparse.ArgumentParser(description=__doc__)
    argparse_args.add_argument('--live',action='store_true',required=True)
    argparse_args.parse_args()
    main()
