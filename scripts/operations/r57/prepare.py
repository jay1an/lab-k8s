"""Import the approved pilot fixture once per T4 node, then run the leased preparation job."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess as sp
import sys
import tempfile
import time

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import maintenance as m
from maintenance import host

script=str(Path(__file__).resolve())
window='r57-prepare'


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def sid():
    return hashlib.sha256(('cache-'+m.token()).encode()).hexdigest()[:16]


def request(name,action,archive=None):
    check(name in host.TARGETS,'invalid compute node')
    return m.request(name,action,archive,stage_id=sid())


def console(name):
    check(name in host.TARGETS and sys.stdin.isatty(),'invalid cache terminal')
    n=sid()
    print(name,'· 按系统提示完成 SSH 与 sudo 认证。仅导入已审核的 CPU 镜像。',flush=True)
    with sp.Popen(m.launch(name,n,staging=True)) as child:
        m.await_listener(name,n,child)
        while child.poll() is None:
            try:
                child.wait(timeout=15)
            except sp.TimeoutExpired:
                try:
                    request(name,'status')
                except (OSError,RuntimeError):
                    pass


@contextlib.contextmanager
def connect(name):
    n=sid()
    title='cache-'+name
    check(title not in m.windows(),'temporary node connection already exists')
    m.clear_disconnected(name,n)
    marker=m.waiting(name,n)
    marker.touch(mode=0o600)
    connected=False
    try:
        sp.run(m.tmux+['new-window','-t','r57:','-n',title,sys.executable,'-IBu',script,'--console',name],check=True)
        deadline=time.monotonic()+300
        while marker.exists():
            check(title in m.windows() and time.monotonic()<deadline,name+' login interrupted')
            time.sleep(.5)
        check(request(name,'status')==name.encode(),name+' unexpected peer')
        connected=True
        yield
    finally:
        ack=False
        if connected:
            try:
                ack=request(name,'close')==b'closed'
            except (OSError,RuntimeError):
                pass
        for _ in range(25):
            if title not in m.windows():
                break
            time.sleep(.1)
        if title in m.windows():
            sp.run(m.tmux+['kill-window','-t','r57:'+title],check=True)
        marker.unlink(missing_ok=True)
        m.clear_disconnected(name,n)
        print(name,'temporary channel closed' if ack else 'temporary close not confirmed',flush=True)
        if connected and not ack and sys.exc_info()[0] is None:
            raise RuntimeError(name+' close acknowledgement missing')


def adapter(name,args):
    # Expose only live reads of the pinned manifest and CRI receipt to the leased job.
    if args==['--namespace','k8s.io','images','list']:
        return request(name,'cache-list')
    if args==['inspecti','--output','json',host.REF]:
        return request(name,'cache-cri')
    raise ValueError('unknown cache verification command')


def verify_cache(name,archive):
    listing=adapter(name,['--namespace','k8s.io','images','list'])
    if len(listing.splitlines())==1:
        print(name,'transferring verified CPU artifact',flush=True)
        check(request(name,'cache-import',archive)==b'cached','import failed')
        listing=adapter(name,['--namespace','k8s.io','images','list'])
    check(listing.decode().splitlines()==['REF TYPE DIGEST',' '.join([host.REF,host.MANIFEST_TYPE,host.PIN])],
          name+' missing manifest')
    cri=json.loads(adapter(name,['inspecti','--output','json',host.REF]))['status']
    check(cri['id']==host.CONFIG and cri['repoDigests']==[host.REF],name+' failed CRI readback')
    print('PASS',name,'pinned manifest, CRI image ID and exact reference',flush=True)


def job_settings(directory,runtime,env,read,lease):
    def write(name,data,executable=False):
        file=directory/name
        file.write_text(data)
        file.chmod(0o700 if executable else 0o600)
        return str(file)
    url='http://'+env['LAB_POLICY_INTERNAL_LISTEN']
    auth=write('lease',lease)
    mapping={}
    for node in host.TARGETS:
        tool=write(node+'-read','#!/bin/sh\nexec '+shlex.join(['/usr/bin/python3','-IB',script,'--read',node])+' "$@"\n',True)
        config=write(node+'.json',json.dumps(dict(node_name=node,ctr=tool,crictl=tool,
                    w2_url=url,w2_token_file=auth,timeout=40)))
        helper=runtime/'node_helper.py'
        mapping[node]=write(node,'#!/bin/sh\nset -eu\n[ "$#" -eq 2 ] && [ "$1" = --node ] && [ "$2" = '+node+' ] || exit 2\n'
            +'export LAB_R57_NODE_CONFIG='+shlex.quote(config)+'\nexec '
            +shlex.join(['/usr/bin/python3','-IB',str(helper)])+' "$@"\n',True)
        for path in (tool,mapping[node]):
            sp.run(['/bin/sh','-n',path],check=True)
    nodes=','.join(host.TARGETS)
    return dict(env,PATH='/usr/bin:/bin',TMPDIR=str(directory),LAB_POLICY_PERSONAL_IMAGE_JOB_ONCE='true',
        LAB_POLICY_PERSONAL_IMAGE_W1_COMMAND=str(runtime/'r57-image-job'),
        LAB_POLICY_PERSONAL_IMAGE_NODES=nodes,LAB_R57_ALLOWED_NODES=nodes,LAB_R57_W2_URL=url,
        LAB_R57_W2_TOKEN_FILE=auth,LAB_R57_W3_URL=env['LAB_POLICY_PERSONAL_IMAGES_W3_URL'],
        LAB_R57_W3_TOKEN_FILE=write('read',read),LAB_R57_PROBE_HELPER='/usr/bin/false',
        LAB_R57_NODE_HELPERS=write('targets.json',json.dumps(mapping)))


def run():
    import review as r
    p=r.p
    with p.single_runner(p.state,'prepare'),contextlib.ExitStack() as stack:
        admin,_,api,env,read,lease=stack.enter_context(r.verified())
        current=r.queue(admin)
        if current==('prepare','completed'):
            print('Already prepared')
            return
        check(current==('prepare','pending'),'not approved for node preparation')
        check(m.status()==set(m.nodes),'original sessions unavailable')
        archive=p.state/'artifacts/blobs'/(host.PIN[7:]+'.oci')
        tmp=stack.enter_context(tempfile.TemporaryDirectory(dir=p.state))
        cfg=job_settings(Path(tmp),p.images/'personal-runtime',env,read,lease)
        for name in host.TARGETS:
            stack.enter_context(connect(name))
        sp.run(m.tmux+['select-window','-t','r57:'+window],check=True)
        print('两台计算节点已连接。按 Ctrl+B 后按 d 离开，镜像准备会继续。',file=sys.__stdout__,flush=True)
        for name in host.TARGETS:
            check(r.queue(admin)==current,'approval changed')
            verify_cache(name,archive)
        check(r.queue(admin)==current,'queue changed')
        print('Running leased prepare job with two live CRI readers',flush=True)
        sp.run([p.base/'lab-policy-personal-job'],env=cfg,check=True,timeout=335)
        check(r.queue(admin)==('prepare','completed'),'job incomplete')
        result=api('/'+r.IMAGE)
        check(result['status']=='ready' and result['visibility']=='private' and not result['allow_public']
              and result.get('jupyter') is True and result['digest']==host.PIN
              and result['environment']=='pi-'+r.IMAGE.replace('-',''),'owner readback failed')
        print('PASS owner reads one ready private CPU image with Jupyter. No workspace started.')


def main(args):
    os.umask(0o077)
    check(os.getuid()==os.geteuid()==1000 and socket.gethostname().split('.')[0]==m.local,'run as jay1an on 01')
    if args==['--prepare']:
        if set(m.windows()) & {window,'preflight'}:
            print('正在进行试点操作，已跳过重复调用，无需重试。',file=sys.stderr)
            raise SystemExit(75)
        check(sys.stdin.isatty(),'interactive SSH and sudo required')
        sp.run(m.tmux+['new-window','-t','r57:','-n',window,sys.executable,'-IBu',script,'--run'],check=True)
        if not sp.check_output(m.tmux+['list-clients','-t','r57']).strip():
            m.attach()
    elif args==['--run']:
        check(os.environ.get('TMUX_PANE') and window in m.windows(),'no preparation window')
        print('正在核对试点身份与审核记录，请等待两台计算节点的认证提示。',flush=True)
        with (m.base/'prepare.log').open('w',buffering=1) as log,contextlib.redirect_stdout(log):
            try:
                run()
                print('prepare exit 0')
            except (Exception,SystemExit) as exc:
                print('prepare stopped',type(exc).__name__,str(exc)[:180] if isinstance(exc,(RuntimeError,SystemExit)) else '')
                raise SystemExit('Preparation stopped. Check prepare.py --status.')
    elif args==['--status']:
        path=m.base/'prepare.log'
        if path.exists():
            for line in path.read_text().splitlines():
                print(line[:200])
        else:
            print('No node preparation log yet')
    elif len(args)==2 and args[0]=='--console':
        console(args[1])
    elif len(args)>2 and args[0]=='--read':
        sys.stdout.buffer.write(adapter(args[1],args[2:]))
    else:
        raise SystemExit('use --prepare or --status')


if __name__=='__main__':
    main(sys.argv[1:])
