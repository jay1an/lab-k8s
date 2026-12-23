"""Real portal -> private selection -> Coder. Only --trial starts the dedicated R44 workspace."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import sys
root=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(root/'scripts/operations/r57'))
import pin
sys.path.insert(0,str(root/'scripts/operations/r57'))
import workspace as run
from workspace import w,p,require,tpl


def browser(session,preview=None,name=None):
    cookies=[dict(name=c.name,value=c.value,url='https://coder.lab.apple1ab.site',secure=True,
                  httpOnly=c.has_nonstandard_attr('HttpOnly')) for c in session.cookies
             if c.domain.lstrip('.') in ('coder.lab.apple1ab.site','lab.apple1ab.site')]
    image,=[i for i in w.api(session,p.platform+'/personal-images')['items'] if i['id']==pin.review.IMAGE]
    require(image['status']=='ready' and image['visibility']=='private','private image unavailable')
    args=dict(cookies=cookies,preview=preview,name=name,version=pin.version,image=image['id'],label=image['name'])
    subprocess.run(['node',Path(__file__).with_suffix('.cjs')],cwd=root,input=json.dumps(args),text=True,
                   timeout=112,check=True)


def trial(s):
    run.store=tpl.folder/'browser.json'
    state=json.loads(run.store.read_text()) if run.store.exists() else {}
    if state.get('deleted'):
        require(state['verify'],'failed trial')
        return print('PASS already verified',state['name'])
    if not state:
        require(run.clean(s) and w.read(s)['status']=='stopped','R44 workspace already in use')
        run.save(state,name='r57-'+secrets.token_hex(5),vid=pin.version)
        browser(s,name=state['name'])
    if 'wid' not in state:
        item,=[x for x in w.api(s,'/api/v2/workspaces?q=owner:me')['workspaces'] if x['name']==state['name']]
        b=run.check_item(item,state)
        run.save(state,wid=item['id'],build=b['id'])
    if not state.get('verify'):
        b=run.wait(s,state)
        if not state.get('install'):
            run.verify(s,state,b,'install')
        run.verify(s,state,b,'verify')
    s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
    run.run(s,pin.version,'--retire')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--preview',type=lambda p:str(Path(p).resolve(strict=True)))
    group.add_argument('--trial',action='store_true')
    a=parser.parse_args()
    require(w.a['username']=='r44qaabf396' and w.a['coder_user_id']==tpl.owner,'wrong user')
    with p.single_runner(p.state,'verify'),w.login(w.a) as session:
        trial(session) if a.trial else browser(session,a.preview)
