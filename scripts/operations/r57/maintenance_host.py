"""Foreground maintenance session. Only fixed named operations, no command arguments."""
import hashlib
import os
import pwd
import signal
import socket
import struct
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

HOSTS = {'lab-control-01', 'lab-control-02', 'lab-t4-01', 'lab-t4-02'}
OLD = 'lab-r57-544b42cea6a67c58'
PREVIOUS = 'lab-r57-41b9a136d5781235'
CID = 'r57-probe-9e51f69c-f8f8-4299-91a6-53177352001b'
PIN = 'sha256:e4a037fe97b11d0f906be1b70d5784ad92ae4d590dbca21ad1f05f931ba36bf5'
REF = 'lab.local/personal@' + PIN
ARCHIVE_SHA = '60894c526e88f718be7aade3572634746b1f51f53911ebda3ed6888ba5135c15'
ARCHIVE_SIZE = 1745817600
CPU = 'lab.local/cpu-dev-diag@sha256:9dac23335e7a9af7548a2cb70b8f88d96145dcb372a710a3d20ac0596a764737'
GPU = 'lab.local/gpu-dev@sha256:c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed'
# The launcher supplies the exact reviewed probe at start, never from a request.
PROBE = None


def slots(ns):
    # An import may leave unrelated names. Never reuse an occupied namespace.
    return [ns] + ['lab-r57-'+hashlib.sha256((ns+str(i)).encode()).hexdigest()[:16]
                   for i in range(1,4)]


def commands(ns, archive, probe):
    """Used on both ends. Wire requests only contain the left-hand names."""
    result = {'names': ['namespaces', 'list', '-q'],
              'create': ['namespaces', 'create', ns]}
    for tag, name in [('old', OLD), ('previous', PREVIOUS), ('active', ns)]:
        prefix = ['--namespace', name]
        result[tag + '-drop'] = ['namespaces', 'rm', name]
        for key, action in {
            'containers': ['containers', 'list'],
            'ids': ['containers', 'list', '-q'],
            'tasks': ['tasks', 'list', '-q'],
            'images': ['images', 'list'],
            'content': ['content', 'list', '-q'],
            'snapshots': ['snapshots', 'list'],
            'stop': ['tasks', 'delete', '--force', CID],
            'delete': ['containers', 'delete', CID],
            'remove': ['images', 'rm', '--sync', REF],
        }.items():
            result[tag + '-' + key] = prefix + action
    prefix = ['--namespace', ns]
    result['import'] = prefix + ['images','import','--base-name','lab.local/personal',
                                 '--digests','--platform','linux/amd64',archive]
    result['probe'] = prefix + ['run','--read-only','--net-host=false','--privileged=false',
        '--user','1000:1000','--cpus','1','--memory-limit','536870912',
        '--mount','type=tmpfs,dst=/tmp','--mount','type=tmpfs,dst=/run',
        REF,CID,'/bin/sh','-c',probe]
    return result


def call(argv, seconds=45):
    return sp.run(argv, stdin=sp.DEVNULL, capture_output=True, timeout=seconds,
                  env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C'}, cwd='/', check=True).stdout


def inspect(host):
    if host == 'lab-control-02':
        path = Path('/var/lib/lab-platform-02/runtime-pack/bin/lab-policy-helper-r50')
        if path.is_symlink() or not path.is_file() or path.stat().st_uid != 0:
            raise ValueError('runtime baseline missing')
        if hashlib.sha256(path.read_bytes()).hexdigest() != '118582555540368767cbdde724fb7a274e77179b8ea636aee693887a807dbaf7':
            raise ValueError('runtime version changed')
        return b'R50 helper verified'
    if host in ('lab-t4-01','lab-t4-02'):
        refs = call(['/usr/bin/ctr','--namespace','k8s.io','images','list','-q']).decode().splitlines()
        return f'CPU cached={CPU in refs}, GPU cached={GPU in refs}'.encode()
    return call(['/usr/bin/ctr','version']).splitlines()[0]


def dispatch(host, ns, action, conn):
    if action == 'status':
        return host.encode()
    if action == 'check':
        return inspect(host)
    if host != 'lab-control-01':
        raise ValueError('read-only host')
    if action == 'probe-version':
        return hashlib.sha256(PROBE.encode()).hexdigest().encode()
    for i, candidate in enumerate(slots(ns)):
        if action.startswith(str(i)+'/'):
            ns,action=candidate,action[2:]
            break
    if action == 'import':
        # Never open a user-controlled path as root. Hash the private copy before use.
        with tempfile.TemporaryDirectory(dir='/var/tmp') as tmp:
            path = str(Path(tmp)/'approved.oci')
            digest = hashlib.sha256()
            remaining = ARCHIVE_SIZE
            with open(path,'xb') as out:
                while remaining:
                    part = conn.recv(min(remaining, 1 << 20))
                    if not part:
                        raise ValueError('short archive')
                    out.write(part)
                    digest.update(part)
                    remaining -= len(part)
            if digest.hexdigest() != ARCHIVE_SHA:
                raise ValueError('archive mismatch')
            call(['/usr/bin/ctr',*commands(ns,path,PROBE)['import']], 330)
            return b'import verified'
    actions = commands(ns, '', PROBE)
    if action not in actions:
        raise ValueError('unsupported action')
    if action == 'probe' or action.endswith('-remove'):
        tag = 'active' if action == 'probe' else action.split('-')[0]
        rows = call(['/usr/bin/ctr',*actions[tag+'-images']]).decode().splitlines()
        if [row.split()[2] for row in rows if row.split() and row.split()[0]==REF] != [PIN]:
            raise ValueError('unexpected probe image')
    if action.endswith(('-stop','-delete')):
        tag = action.split('-')[0]
        rows = call(['/usr/bin/ctr',*actions[tag+'-containers']]).decode().splitlines()
        if [row.split()[:2] for row in rows[1:] if row.strip()] != [[CID,REF]]:
            raise ValueError('unexpected probe container')
    return call(['/usr/bin/ctr',*actions[action]], 85 if action.endswith('-remove') else 42)


def serve(host, nonce):
    if (host not in HOSTS or socket.gethostname().split('.')[0]!=host or
            os.geteuid()!=0 or os.environ.get('SUDO_USER')!='jay1an' or
            len(nonce)!=16 or not all(c in '0123456789abcdef' for c in nonce) or
            not sys.stdin.isatty()):
        sys.exit('wrong operator, host or terminal')
    uid=pwd.getpwnam('jay1an').pw_uid
    ns='lab-r57-'+nonce
    path=Path('/run/lab-r57-'+nonce+'.sock')
    os.umask(0o077)
    os.chdir('/')
    def end(signum, frame):
        raise SystemExit(0)
    for sig in (signal.SIGHUP,signal.SIGTERM,signal.SIGINT):
        signal.signal(sig,end)
    listen(host,ns,path,uid)


def ready_title(host, ns):
    return 'R57-ready-'+host+'-'+ns


def listen(host,ns,path,uid):
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(str(path))
        try:
            path.chmod(0o600)
            os.chown(path,uid,-1)
            server.listen(4)
            # A terminal title is an availability hint only. The client still
            # checks the authenticated socket's actual host before advancing.
            if sys.stdout.isatty():
                print('\033]2;'+ready_title(host,ns)+'\007',end='',flush=True)
            print(host,'R57 session active. Ctrl+C to end this host.',flush=True)
            server.settimeout(10)
            last=time.monotonic()
            while time.monotonic()-last<120:
                try:
                    conn,_=server.accept()
                except socket.timeout:
                    continue
                with conn:
                    conn.settimeout(15)
                    if struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))[1]!=uid:
                        continue
                    try:
                        raw=bytearray()
                        while len(raw)<40:
                            ch=conn.recv(1)
                            if not ch or ch==b'\n':
                                break
                            raw.extend(ch)
                        action=raw.decode('ascii')
                        if action=='close':
                            conn.sendall(b'OK\nclosed')
                            return
                        if action!='status':
                            print(host,ascii(action),flush=True)
                        data=dispatch(host,ns,action,conn)
                        last=time.monotonic()
                        conn.sendall(b'OK\n'+data)
                    except Exception as e:
                        detail=type(e).__name__.encode()
                        if isinstance(e,sp.CalledProcessError):
                            detail+=b' '+e.stderr[-300:]
                        try:
                            conn.sendall(b'ERROR\n'+detail)
                        except OSError:
                            pass
        finally:
            path.unlink(missing_ok=True)
