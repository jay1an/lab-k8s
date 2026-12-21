import sys,json,time,os,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from stage import w,r,qa,require,version,k
import verify as q
def check(s,b,pods,kind,mode):
    state=qa/(kind+'-state.json')
    q.probe=Path(__file__).with_name('check_env.py')
    pod,=pods()
    if not state.exists():
        require(mode=='install','not seeded')
        q.transfer()
        state.write_text(json.dumps(dict(name=q.name,pod=pod['metadata']['uid'],sha=q.digest(q.probe))))
    record=json.loads(state.read_text())
    q.name=record['name']
    require(q.digest(q.probe)==record['sha'],'probe changed')
    if mode=='recheck':require(pod['metadata']['uid']!=record['pod'],'same pod')
    q.terminal(s,b,mode)
    if mode=='recheck':
        q.transfer(True)
        k('-n',w.ns,'exec',pod['metadata']['name'],'-c','dev','--','rmdir','/exchange/'+q.name)
        state.rename(qa/(q.name+'-done.json'))
if __name__=='__main__':
    mode=sys.argv[1]
    v=version(r.cpu)
    q.state=qa/'transition.json'
    with w.login(w.a) as s:
        s.headers['X-CSRF-Token']=w.unquote(next(c.value for c in s.cookies if c.name=='csrf_token'))
        b=w.read(s)
        require(b['template_version_id']==v,'wrong version')
        if mode=='install':
            require(b['id']==(qa/'cpu-build').read_text(),'changed')
        else:
            require(mode=='recheck' and b['id']==json.loads(q.state.read_text())['id'],'state')
            if b['status']=='stopped':b=q.transition(s,b,'start')
        require(b['status']=='running' and b['template_version_id']==v,'not running')
        check(s,b,w.pods,'cpu',mode)
        q.transition(s,b,'stop')
        if mode=='recheck':(qa/'cpu-pass').write_text(v)
