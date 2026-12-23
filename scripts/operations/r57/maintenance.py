#!/usr/bin/python3 -IB
"""Project-scoped foreground consoles. No saved password, keys, sudoers or boot service."""
import ast
import errno
import fcntl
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
    if hashlib.sha256(data).hexdigest()!='3d2c59d08897597ad2fff1f08e891db40056e1197d916afaab05fb5a28506c8a':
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


def launch(name,n,staging=False):
    script=(here/'maintenance_host.py').read_text()
    if staging and name not in host.TARGETS:
        raise ValueError('wrong cache host')
    script+='\nSTAGING='+repr(staging)+'\nPROBE='+repr(probe_source() if name==local else None)
    script+='\nserve('+repr(name)+','+repr(n)+')\n'
    compile(script,'maintenance_host','exec')
    command=['/usr/bin/sudo','-k','--','/usr/bin/python3','-IBu','-c',script]
    if name==local:
        return command
    return ssh+['-L',channel(name,n)+':'+channel(local,n),'jay1an@192.168.1.'+str(nodes[name]),
        'test "$(hostname -s)" = '+name+' && exec '+shlex.join(command)]


def waiting(name,n):
    return base/('waiting-'+name+'-'+n)


def request(name,action,archive=None,*,stage_id=None):
    n=stage_id or token()
    if name!=local and waiting(name,n).exists():
        raise ConnectionError('waiting for host authentication')
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(5 if action in ('status','close','probe-version') else (520 if stage_id else 370))
        conn.connect(channel(name,n))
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
        label='offline'
        try:
            if request(name,'status').decode()==name:
                active.add(name)
                label='active'
        except TimeoutError:
            label='busy or not responding'
        except (OSError,RuntimeError):
            pass
        if (base/'id').exists() and waiting(name,token()).exists():
            try:
                if name in windows():
                    label='waiting for authentication'
            except sp.CalledProcessError:
                pass
        print(name,label)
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


def windows():
    return sp.check_output(tmux+['list-windows','-t','r57','-F','#{window_name}'],text=True,stderr=sp.DEVNULL).splitlines()


def current_probe():
    expected=hashlib.sha256(probe_source().encode()).hexdigest().encode()
    try:
        return request(local,'probe-version')==expected
    except RuntimeError as exc:
        # First-release consoles have no version verb.
        if str(exc)!="operation failed: b'ValueError'":
            raise
        return False


def refresh_if_needed():
    if local not in windows() or current_probe():
        return
    if not sys.stdin.isatty():
        raise SystemExit('Run --resume from the 01 terminal to load the reviewed probe')
    with (root/'target/r57-live/cpu01/runner.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Pilot busy. Keeping all sessions.')
        if len(set(windows()) & set(nodes))<2:
            raise SystemExit('Only one console remains. Reconnect another host before refreshing.')
        print('仅更新 01 的镜像检查程序，其他三台保持连接。请在 01 窗口按提示完成 sudo 认证。',flush=True)
        if request(local,'close')!=b'closed':
            raise RuntimeError('local console did not close')
        for _ in range(50):
            if local not in windows():
                return
            time.sleep(.1)
        raise RuntimeError('waiting for previous 01 console to exit')


def resume():
    token()
    if 'preflight' in windows():
        raise SystemExit('A connection check is already running')
    refresh_if_needed()
    sp.run(tmux+['new-window','-t','r57:','-n','preflight',sys.executable,'-IBu',
                 str(Path(__file__).resolve()),'--preflight'],check=True)
    if not sp.check_output(tmux+['list-clients','-t','r57']).strip():
        attach()


def clear_disconnected(name,n):
    # OpenSSH may leave the local forwarding socket after an interrupted login.
    path=Path(channel(name,n))
    if name==local or not os.path.lexists(path):
        return
    if path.is_symlink() or not path.is_socket() or path.stat().st_uid!=os.getuid():
        raise RuntimeError('unexpected forwarding path')
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(2)
        if client.connect_ex(str(path))!=errno.ECONNREFUSED:
            raise RuntimeError('previous forwarding socket may be active')
    path.unlink()


def connect_all():
    # Only one login prompt at a time. Never read a terminal or send keystrokes.
    n=token()
    for name in nodes:
        if name not in windows():
            clear_disconnected(name,n)
            if name!=local:
                waiting(name,n).touch(mode=0o600)
            cmd=[sys.executable,'-IBu',str(Path(__file__).resolve()),'--console',name]
            sp.run(tmux+['new-window','-t','r57:','-n',name,*cmd],check=True)
        while True:
            try:
                if request(name,'status').decode()==name:
                    break
            except (OSError,RuntimeError):
                pass
            if name not in windows():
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
            if result.returncode==75:
                print('Pilot already running. No second probe started.',file=log,flush=True)
            else:
                print('pilot exit',result.returncode,file=log,flush=True)
        except (OSError,RuntimeError,sp.SubprocessError) as e:
            print('Preflight stopped',str(e)[:160],file=log,flush=True)
            print('检查中止，请用 --status 查看状态，--resume 继续连接剩余主机。',flush=True)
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
            waiting(name,n).unlink(missing_ok=True)
            Path(channel(name,n)).unlink(missing_ok=True)
    (base/'id').unlink()
    if closed!=set(nodes):
        raise SystemExit('No reachable project sessions. Closure not confirmed on '+', '.join(sorted(set(nodes)-closed)))
    print('PASS four close acknowledgements, all project consoles offline')


def await_listener(name,n,child):
    # SSH binds its local socket before remote sudo has even prompted. Do not
    # open forwarding channels until the remote listener announces readiness.
    if name==local:
        return
    while child.poll() is None:
        title=sp.check_output(tmux+['display-message','-p','-t',os.environ['TMUX_PANE'],
                                    '#{pane_title}'],text=True).strip()
        if title==host.ready_title(name,'lab-r57-'+n):
            waiting(name,n).unlink(missing_ok=True)
            return
        time.sleep(.4)


def main(args):
    if os.getuid()!=1000 or os.geteuid()!=1000 or socket.gethostname().split('.')[0]!=local:
        raise SystemExit('Run as jay1an on lab-control-01, without sudo')
    os.umask(0o077)
    base.mkdir(mode=0o700,exist_ok=True)
    if base.is_symlink() or base.stat().st_uid!=1000 or base.stat().st_mode & 0o077:
        raise SystemExit('unsafe console directory')
    if args==['--start']:
        start()
    elif args==['--resume']:
        resume()
    elif args==['--attach']:
        attach()
    elif args==['--stop']:
        if (base/'id').exists():
            stop()
        else:
            print('No window record')
    elif args==['--status']:
        active=status()
        if local in active and not current_probe():
            print('01 仍在使用旧版检查程序，请在 01 终端用 --resume 更新。')
        report=base/'preflight.log'
        if report.exists():
            print('历史预检记录（仅表示检查完成时的状态）')
            for line in report.read_text(errors='replace').splitlines():
                if line.startswith(('lab-control-', 'lab-t4-', 'PASS ', 'CPU status','CPU runtime checks','pilot exit','Pilot already running','Preflight stopped')):
                    print(line[:200])
        prep=base/'prepare.log'
        if prep.exists():
            print('最近一次计算节点准备记录')
            for line in prep.read_text(errors='replace').splitlines():
                if line.startswith(('PASS lab-t4-', 'PASS owner reads ', 'Private pilot prepare completed ', 'prepare exit ', 'prepare stopped')):
                    print(line[:200])
    elif len(args)==2 and args[0]=='--console' and args[1] in nodes:
        print(args[1], '· 请按系统提示认证，通过后自动进入下一步。',flush=True)
        n=token()
        cmd=launch(args[1],n)
        # Maintain liveness while this specific foreground console is running.
        with sp.Popen(cmd) as child:
            await_listener(args[1],n,child)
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
        if not current_probe():
            raise SystemExit('Run --resume to load the updated 01 probe')
        env=dict(os.environ,LAB_R57_CONSOLE=token())
        os.execve(sys.executable,[sys.executable,'-IBu',str(here/'pilot.py'),'--probe'],env)
    else:
        raise SystemExit('--start | --resume | --attach | --status | --check | --probe | --stop')


if __name__=='__main__':
    try:
        main(sys.argv[1:])
    except (OSError,RuntimeError,ValueError) as exc:
        sys.exit(str(exc))
