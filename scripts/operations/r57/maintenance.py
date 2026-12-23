#!/usr/bin/python3 -IB
"""Project-scoped foreground consoles. No saved password, keys, sudoers or boot service."""
import ast
import hashlib
import os
from pathlib import Path
import secrets
import shlex
import socket
import subprocess as sp
import sys
import time

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import maintenance_host as host

root=here.parents[2]
base=Path('/run/user/1000/lab-r57')
nodes={'lab-control-01':205,'lab-control-02':206,'lab-t4-01':210,'lab-t4-02':211}
local='lab-control-01'
tmux=['/usr/bin/tmux','-f','/dev/null','-S',str(base/'console')]
ssh=['/usr/bin/ssh','-tt','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10',
     '-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-o','ControlPath=none',
     '-o','ForwardAgent=no','-o','ForwardX11=no','-o','ExitOnForwardFailure=yes']


def probe_source():
    data=(root/'deploy/workspace-images/personal-runtime/helpers.py').read_bytes()
    if hashlib.sha256(data).hexdigest()!='884dd08f6ea82e4dc3206cd231403fe755ac38ebd2d16f0d9ddfe9709a90f4f8':
        raise ValueError('review changed probe first')
    assignment,=[n for n in ast.parse(data).body if isinstance(n,ast.Assign)
                 and getattr(n.targets[0],'id',None)=='PROBE_SCRIPT']
    return ast.literal_eval(assignment.value)


def token():
    n=(base/'id').read_text().strip()
    if len(n)!=16 or any(c not in '0123456789abcdef' for c in n):
        raise ValueError('invalid window id')
    return n


def channel(name,n):
    return '/run/lab-r57-'+n+'.sock' if name==local else str(base/(name+'-'+n))


def launch(name,n):
    script=(here/'maintenance_host.py').read_text()
    script+='\nPROBE='+repr(probe_source())+'\nserve('+repr(name)+','+repr(n)+')\n'
    compile(script,'maintenance_host','exec')
    command=['/usr/bin/sudo','-k','--','/usr/bin/python3','-IBu','-c',script]
    if name==local:
        return command
    return ssh+['-L',channel(name,n)+':'+channel(local,n),'jay1an@192.168.1.'+str(nodes[name]),
        'test "$(hostname -s)" = '+name+' && exec '+shlex.join(command)]


def request(name,action,archive=None):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(5 if action in ('status','close') else 370)
        conn.connect(channel(name,token()))
        conn.sendall(action.encode()+b'\n')
        if archive:
            with archive.open('rb') as f:
                if os.fstat(f.fileno()).st_size!=host.ARCHIVE_SIZE:
                    raise ValueError('wrong archive size')
                conn.sendfile(f)
            conn.shutdown(socket.SHUT_WR)
        with conn.makefile('rb') as reader:
            if reader.readline(64)!=b'OK\n':
                raise RuntimeError('operation failed: '+ascii(reader.read(500)))
            return reader.read()


def ctr(args):
    archive=root/'target/r57-live/cpu01/artifacts/blobs'/(host.PIN[7:]+'.oci')
    probe=probe_source()
    for i,ns in enumerate(host.slots('lab-r57-'+token())):
        for key,val in host.commands(ns,str(archive),probe).items():
            if val==args:
                payload=request(local,str(i)+'/'+key,archive if key=='import' else None)
                sys.stdout.buffer.write(payload)
                return
    raise ValueError('unrecognized probe operation')


def status():
    active=set()
    for name in nodes:
        try:
            if request(name,'status').decode()==name:
                active.add(name)
        except (OSError,RuntimeError):
            pass
        print(name,'active' if name in active else 'offline')
    return active


def start():
    if not sys.stdin.isatty():
        raise SystemExit('Open an interactive terminal on lab-control-01')
    if (base/'id').exists():
        raise SystemExit('Existing record: use --status, --attach or --stop')
    n=secrets.token_hex(8)
    with (base/'id').open('x') as f:
        f.write(n)
    (base/'preflight.log').unlink(missing_ok=True)
    try:
        sp.run(tmux+['new-session','-d','-s','r57','-n','preflight',sys.executable,'-IBu',
                     str(Path(__file__).resolve()),'--preflight'],check=True)
    except (OSError,sp.CalledProcessError):
        (base/'id').unlink()
        raise
    attach()


def connect_all():
    # Only one login prompt at a time. Never read a terminal or send keystrokes.
    for name in nodes:
        cmd=[sys.executable,'-IBu',str(Path(__file__).resolve()),'--console',name]
        sp.run(tmux+['new-window','-t','r57:','-n',name,*cmd],check=True)
        while True:
            try:
                if request(name,'status').decode()==name:
                    break
            except (OSError,RuntimeError):
                pass
            windows=sp.check_output(tmux+['list-windows','-t','r57','-F','#{window_name}'],text=True)
            if name not in windows.splitlines():
                raise RuntimeError(name+' disconnected before verification')
            time.sleep(2)
    sp.run(tmux+['select-window','-t','r57:preflight'],check=True)
    if status()!=set(nodes):
        raise RuntimeError('A previously connected host is offline')
    print('四台主机已连接，正在检查并重试 CPU 镜像。按 Ctrl+B，松开后按 d 可离开。',flush=True)


def preflight():
    with (base/'preflight.log').open('w') as log:
        try:
            connect_all()
            for name in nodes:
                print(name,request(name,'check').decode().strip(),file=log,flush=True)
            result=sp.run([sys.executable,'-IBu',str(Path(__file__).resolve()),'--probe'],
                          stdout=log,stderr=sp.STDOUT)
            print('pilot exit',result.returncode,file=log,flush=True)
        except (OSError,RuntimeError,sp.SubprocessError) as e:
            print('Preflight stopped',str(e)[:160],file=log,flush=True)
            print('检查中止，请用 --status 查看连接状态。可用 --stop 关闭本次连接后重新开始。',flush=True)
            return


def attach():
    env=os.environ.copy()
    env.pop('TMUX',None)
    os.execve(tmux[0],tmux+['attach-session','-t','=r57'],env)


def stop():
    n=token()
    closed=set()
    for name in nodes:
        try:
            if request(name,'close')==b'closed':
                closed.add(name)
        except (OSError,RuntimeError):
            pass
    time.sleep(1)
    # Dedicated tmux socket, never the user's normal server.
    sp.run(tmux+['kill-session','-t','=r57'],stderr=sp.DEVNULL)
    time.sleep(1)
    if status():
        raise SystemExit('Some consoles are still accepting requests')
    for name in nodes:
        if name!=local:
            Path(channel(name,n)).unlink(missing_ok=True)
    (base/'id').unlink()
    if closed!=set(nodes):
        raise SystemExit('No reachable project sessions. Closure not confirmed on '+', '.join(sorted(set(nodes)-closed)))
    print('PASS four close acknowledgements, all project consoles offline')


def main(args):
    if os.getuid()!=1000 or os.geteuid()!=1000 or socket.gethostname().split('.')[0]!=local:
        raise SystemExit('Run as jay1an on lab-control-01, without sudo')
    os.umask(0o077)
    base.mkdir(mode=0o700,exist_ok=True)
    if base.is_symlink() or base.stat().st_uid!=1000 or base.stat().st_mode & 0o077:
        raise SystemExit('unsafe console directory')
    if args==['--start']:
        start()
    elif args==['--attach']:
        attach()
    elif args==['--stop']:
        if (base/'id').exists():
            stop()
        else:
            print('No window record')
    elif args==['--status']:
        status()
        report=base/'preflight.log'
        if report.exists():
            for line in report.read_text(errors='replace').splitlines():
                if line.startswith(('lab-control-', 'lab-t4-', 'PASS ', 'CPU status', 'pilot exit','Preflight stopped')):
                    print(line[:200])
    elif len(args)==2 and args[0]=='--console' and args[1] in nodes:
        print(args[1], '· 请按系统提示认证，通过后自动进入下一步。',flush=True)
        cmd=launch(args[1],token())
        # Maintain liveness while this specific foreground console is running.
        with sp.Popen(cmd) as child:
            while child.poll() is None:
                try:
                    child.wait(timeout=15)
                except sp.TimeoutExpired:
                    try:
                        request(args[1],'status')
                    except (OSError,RuntimeError):
                        pass
            if child.returncode:
                sys.exit('console disconnected')
    elif args==['--preflight']:
        preflight()
    elif args and args[0]=='--ctr':
        ctr(args[1:])
    elif args==['--check']:
        for name in nodes:
            print(name,request(name,'check').decode().strip())
    elif args==['--probe']:
        if request(local,'status').decode()!=local:
            raise SystemExit('01 offline')
        env=dict(os.environ,LAB_R57_CONSOLE=token())
        os.execve(sys.executable,[sys.executable,'-IBu',str(here/'pilot.py'),'--probe'],env)
    else:
        raise SystemExit('--start | --attach | --status | --check | --probe | --stop')


if __name__=='__main__':
    try:
        main(sys.argv[1:])
    except (OSError,RuntimeError,ValueError) as exc:
        sys.exit(str(exc))
