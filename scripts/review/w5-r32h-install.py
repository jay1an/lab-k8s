import fcntl, json, os, pathlib, pty, select, struct, subprocess, tempfile, termios, time
ROOT=pathlib.Path('/home/jay1an/coder/development')
WORK=ROOT/'deploy/coder-pilot/workspace'
TERRAFORM='/home/jay1an/coder/toolchain/bin/terraform'
out={'checks':[],'passed':0,'failed':0}
def check(name, fn):
    try: ok, ev = fn()
    except Exception as e: ok, ev = False, {'error':type(e).__name__+': '+str(e)[:400]}
    out['checks'].append({'check':name,'passed':bool(ok),'evidence':ev})
    print(json.dumps({'check':name,'passed':bool(ok),'evidence':ev}), flush=True)
    out['passed' if ok else 'failed']+=1
with tempfile.TemporaryDirectory(prefix='w5-r32h-install-') as d:
    root=pathlib.Path(d); cfg=root/'terraform'; cfg.mkdir(); (cfg/'scripts').symlink_to(WORK/'scripts', target_is_directory=True)
    source=(WORK/'main.tf').read_text()
    block=source.split('resource "coder_script" "workspace_startup" {',1)[1].split('script       = ',1)[1].split('\n}',1)[0]
    (cfg/'main.tf').write_text('locals {\n startup = '+block+'\n}\n')
    rendered=subprocess.run([TERRAFORM,'console','-no-color'],cwd=cfg,input='jsonencode(local.startup)\n',text=True,capture_output=True,timeout=30,check=True)
    startup=json.loads(json.loads(rendered.stdout))
    bindir=root/'bin'; home=root/'home'; home.mkdir()
    startup=startup.replace('/tmp/coder-bin',str(bindir))
    inst=subprocess.run(['/bin/sh','-s'],input=startup,text=True,capture_output=True,env={**os.environ,'HOME':str(home)},timeout=20)
    wrapper=bindir/'workspace-status'
    check('terraform-rendered-install', lambda: (inst.returncode==0 and wrapper.exists() and os.access(wrapper,os.X_OK),
        {'exit':inst.returncode,'stderr':inst.stderr[-300:],'wrapper':str(wrapper),'mode':oct(wrapper.stat().st_mode & 0o777) if wrapper.exists() else None}))
    def login():
        r=subprocess.run(['/bin/bash','-lc','command -v workspace-status'],text=True,capture_output=True,env={**os.environ,'HOME':str(home)},timeout=5)
        return r.returncode==0 and str(bindir) in r.stdout, {'rc':r.returncode,'out':r.stdout.strip(),'err':r.stderr[-200:]}
    check('login-discoverability',login)
    def nonlogin():
        env={**os.environ,'HOME':str(home),'PATH':'/usr/local/bin:/usr/bin:/bin'}
        r=subprocess.run(['/bin/sh','-c','command -v workspace-status'],text=True,capture_output=True,env=env,timeout=5)
        return r.returncode==0 and str(bindir) in r.stdout, {'rc':r.returncode,'out':r.stdout.strip(),'err':r.stderr[-200:],'PATH':env['PATH']}
    check('nonlogin-discoverability',nonlogin)
    def non_tty(mode=None):
        args=[str(wrapper)]+(['--format',mode] if mode else [])
        env={**os.environ,'HOME':str(home)}
        r=subprocess.run(args,text=True,capture_output=True,env=env,timeout=10)
        data=r.stdout
        if mode in (None,'json'):
            try: json.loads(data); valid=True
            except Exception: valid=False
        else: valid=True
        return r.returncode==0 and valid and '\x1b[' not in data, {'rc':r.returncode,'valid_json':valid,'ansi':'\x1b[' in data,'stdout':data[:300],'stderr':r.stderr[-200:]}
    check('nonTTY-default-json',lambda:non_tty(None))
    check('nonTTY-explicit-json',lambda:non_tty('json'))
    def text_mode():
        r=subprocess.run([str(wrapper),'--format','text'],text=True,capture_output=True,env={**os.environ,'HOME':str(home)},timeout=10)
        lines=[x for x in r.stdout.splitlines() if x.strip()]
        return r.returncode==0 and len(lines)>=2 and '\x1b[' not in r.stdout, {'rc':r.returncode,'lines':len(lines),'stdout':r.stdout[:400],'stderr':r.stderr[-200:]}
    check('nonTTY-text-multiline',text_mode)
    def tui():
        master,slave=pty.openpty(); fcntl.ioctl(master,termios.TIOCSWINSZ,struct.pack('HHHH',24,80,0,0))
        env={**os.environ,'HOME':str(home),'TERM':'xterm-256color'}
        p=subprocess.Popen([str(wrapper)],stdin=slave,stdout=slave,stderr=slave,env=env,close_fds=True)
        os.close(slave); buf=b''; deadline=time.monotonic()+5
        try:
            while time.monotonic()<deadline:
                r,_,_=select.select([master],[],[],0.2)
                if r:
                    try: buf+=os.read(master,4096)
                    except OSError: break
                if b'\x1b[' in buf and p.poll() is None:
                    time.sleep(0.3); os.write(master,b'q'); break
            p.wait(timeout=5)
        finally:
            if p.poll() is None: p.kill(); p.wait()
            os.close(master)
        return p.returncode==0 and b'\x1b[' in buf, {'rc':p.returncode,'tui_escape':b'\x1b[' in buf,'bytes':len(buf)}
    check('PTY-TUI-q-exit',tui)
print(json.dumps({'passed':out['passed'],'failed':out['failed'],'checks':out['checks']},indent=2))
