"""02 isolated recovery. Optional web services have only a private loopback."""
import contextlib
import http.client
import re
import socket
import hashlib
import json
import os
from pathlib import Path
import resource
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

ctr = ['/usr/bin/ctr', '-n', 'lab-cloud-stage']
pg = 'docker.io/library/postgres:16-alpine'
nc = 'docker.io/library/nextcloud:stable-apache-nas99'
roots = {nc: 'sha256:401a8e736e0dd1b492bd803abbdadac2a012066497992c248c5520b3fa602a0d',
         pg: 'sha256:f2f98726820d0342055351c6e9d36e705f5bfffb3dd53ff556325114b08afb6d'}
mib = 1024**2


def check(ok, why):
    if not ok:
        raise RuntimeError(why)


def receive(stream, dest):
    header = json.loads(stream.readline(1024))
    for key, maximum in [('db',128),('app',512),('files',1536)]:
        left, digest = header[key]
        check(0 < left <= maximum*mib, 'bad stream size')
        sha = hashlib.sha256()
        with (dest/key).open('xb') as f:
            while left:
                block = stream.read(min(left, 4*mib))
                check(block, 'truncated '+key)
                sha.update(block)
                f.write(block)
                left -= len(block)
        check(sha.hexdigest() == digest, 'invalid digest '+key)
    check(stream.read(4) == b'END\n', 'incomplete stream')


def restore_links(dest, pending):
    # No archive-controlled links exist while regular entries are being written.
    # Resolve in a virtual tree so even link/../ sequences never touch the host.
    links = {}
    for name, hard, target in pending:
        check(name not in links and len(name.parts) > 1 and not (dest/name).exists(),
              'duplicate or overlapping application link')
        check(target, 'empty application link')
        path = Path(target)
        if path.is_absolute():
            check(not hard and path.is_relative_to('/var/www/html'),
                  'link outside Nextcloud application')
            path = Path('_data')/path.relative_to('/var/www/html')
        elif not hard:
            path = name.parent/path
        check(path.parts and path.parts[0] == '_data', 'link outside application archive')
        links[name] = (hard, path)
    # Reserve all parents before creating any links. A link cannot be a parent.
    for name in links:
        check(not any(parent in links for parent in name.parents), 'link used as directory')
        (dest/name).parent.mkdir(parents=True, exist_ok=True)
    plan = []
    for name, (hard, path) in links.items():
        parts = list(reversed(path.parts[1:]))
        current = Path('_data')
        hops = 0
        while parts:
            part = parts.pop()
            if part == '..':
                check(current != Path('_data'), 'application link escapes root')
                current = current.parent
                continue
            current /= part
            if current in links:
                hops += 1
                check(hops <= 40, 'application link cycle or excessive depth')
                nested_hard, nested = links[current]
                check(not hard or nested_hard, 'hard link to symlink')
                parts.extend(reversed(nested.parts[1:]))
                current = Path('_data')
            elif parts:
                check((dest/current).is_dir(), 'application link traverses missing directory')
        target = dest/current
        check(target.is_file() or (not hard and target.is_dir()), 'missing application link target')
        plan.append((dest/name, hard, target))
    for link, hard, target in plan:
        if hard:
            os.link(target, link, follow_symlinks=False)
        else:
            link.symlink_to(os.path.relpath(target, link.parent))


def unpack(source, dest, prefixes, flat_app=False):
    is_app = prefixes == {'_data'}
    limit = (min(3000*mib, shutil.disk_usage(dest).free - 2048*mib)
             if is_app else 1600*mib)
    check(limit > 0, 'insufficient unpack space')
    used = count = 0
    pending = []
    with tarfile.open(source, mode='r|*') as archive:
        for item in archive:
            name = Path(item.name)
            if flat_app:
                check(is_app and not name.is_absolute() and '..' not in name.parts, 'unsafe application path')
                name=Path('_data')/name
                if item.islnk():
                    item.linkname=str(Path('_data')/item.linkname)
            check(name.parts and not name.is_absolute() and '..' not in name.parts, 'unsafe path')
            if name.parts[0] not in prefixes:
                continue
            path = dest/name
            if item.isdir():
                path.mkdir(parents=True, exist_ok=True)
                continue
            if item.issym() or item.islnk():
                check(is_app, 'link in user data')
                pending.append((name, item.islnk(), item.linkname))
                continue
            check(item.isreg(), 'special archive entry type '+item.type.hex())
            check(0 <= item.size <= limit-used,
                  f'archive exceeds space budget at {used//mib} MiB, limit {limit//mib} MiB')
            used += item.size
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(item) as src, path.open('xb') as f:
                shutil.copyfileobj(src, f, 1024*1024)
            count += 1
    if is_app:
        hard = sum(entry[1] for entry in pending)
        print('Application files', count, 'MiB', used//mib,
              'symlinks', len(pending)-hard, 'hard links', hard, flush=True)
        restore_links(dest, pending)
    return count


def diagnostic(raw):
    keywords = (b'not unpacked', b'not found', b'permission denied', b'invalid argument',
                b'no space left', b'not permitted', b'connection refused', b'no such file',
                b'could not connect', b'sqlstate', b'redis', b'php fatal', b'exception',
                b'failed to mount', b'failed to create', b'unknown flag', b'initdb', b'pg_restore')
    return [k.decode() for k in keywords if k in raw.lower()]


def run(args, timeout=150):
    p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=timeout)
    if p.returncode:
        print('Subprocess exit', p.returncode, diagnostic(p.stdout+p.stderr), flush=True)
        raise RuntimeError('check failed in current step')
    return p.stdout


def prepare():
    refs = {row[0]:row[2] for row in (line.split() for line in
            run(ctr+['images','list']).decode().splitlines()) if len(row)>=3}
    for ref, digest in roots.items():
        check(refs.get(ref) == digest, 'image changed '+ref)
        print('Preparing isolated snapshot', ref, flush=True)
        mount = Path(tempfile.mkdtemp(dir='/run',prefix='cloud-image-'))
        try:
            run(ctr+['images','mount','--platform','linux/amd64',ref,str(mount)])
        finally:
            if os.path.ismount(mount):
                run(ctr+['images','unmount','--rm',str(mount)])
            mount.rmdir()


def bind(src, dst, access='ro'):
    return ['--mount', f'type=bind,src={src},dst={dst},options=rbind:{access}']


def command(uid, image, name, mounts, args):
    return ctr+['run','--rm','--platform','linux/amd64','--user',uid]+mounts+[image,name]+args


db_script = """
set -eu
umask 077
for tool in initdb pg_ctl pg_restore psql; do
    command -v "$tool" >/dev/null || { echo "missing-$tool" > /trial/step; exit 1; }
done
test -r /trial/input || { echo missing-input > /trial/step; exit 1; }
echo initdb > /trial/step
initdb -U postgres -D /trial/data -A trust --no-locale -E UTF8 >/dev/null
echo start > /trial/step
pg_ctl -D /trial/data -o "-k /trial/socket -c listen_addresses='' -c shared_buffers=32MB" -w start >/dev/null
trap 'pg_ctl -D /trial/data -m immediate stop >/dev/null' EXIT
export PGHOST=/trial/socket PGDATABASE=postgres PGUSER=postgres
echo restore > /trial/step
pg_restore --exit-on-error --no-owner --no-privileges -w -d postgres /trial/input
echo counts > /trial/step
psql -XAtw -v ON_ERROR_STOP=1 -c "select count(*) from pg_tables where schemaname='public';
select count(*) from oc_users; select count(*) from oc_storages; select count(*) from oc_mounts;
select count(*) from oc_filecache;" > /trial/counts
for i in $(seq 1 360); do test ! -f /trial/stop || exit 0; sleep 1; done
exit 2
"""
override = """<?php
$CONFIG = [
 'dbtype'=>'pgsql', 'dbhost'=>'/trial/socket', 'dbport'=>'5432',
 'dbname'=>'postgres', 'dbuser'=>'postgres', 'dbpassword'=>'',
 'datadirectory'=>'/archive-store/nextcloud-data',
 'memcache.local'=>'', 'memcache.distributed'=>'', 'memcache.locking'=>'',
 'filelocking.enabled'=>false, 'log_type'=>'file', 'logfile'=>'/tmp/nextcloud.log',
 'appstoreenabled'=>false, 'updatechecker'=>false, 'has_internet_connection'=>false,
 'mail_smtpmode'=>'null'
];
"""


redis = 'docker.io/library/redis:7-alpine'
nginx = 'docker.io/library/nginx:1.27-alpine'
web_roots = {
    redis: 'sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe',
    nginx: 'sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10',
}
host = 'cloud.lab.apple1ab.site'
apache_conf = """ServerRoot /etc/apache2
ServerName cloud.lab.apple1ab.site
Listen 127.0.0.1:8081
PidFile /tmp/apache.pid
DefaultRuntimeDir /tmp
ErrorLog /tmp/apache-error.log
IncludeOptional /etc/apache2/mods-enabled/*.load
TypesConfig /etc/mime.types
User #99
Group #99
DocumentRoot /var/www/html
DirectoryIndex index.php
<Directory /var/www/html>
  Options FollowSymLinks
  AllowOverride All
  Require all granted
</Directory>
<FilesMatch "[.]php$">
  SetHandler application/x-httpd-php
</FilesMatch>
"""
proxy_conf = """daemon off;
pid /tmp/nginx.pid;
error_log stderr warn;
worker_processes 1;
events { worker_connections 128; }
http {
  access_log off;
  client_body_temp_path /tmp/body;
  proxy_temp_path /tmp/proxy;
  fastcgi_temp_path /tmp/fastcgi;
  scgi_temp_path /tmp/scgi;
  uwsgi_temp_path /tmp/uwsgi;
  server {
    listen 127.0.0.1:8080;
    server_name cloud.lab.apple1ab.site;
    location / {
      proxy_set_header Host $host;
      proxy_set_header X-Forwarded-Proto https;
      proxy_set_header X-Forwarded-For $remote_addr;
      proxy_buffer_size 32k;
      proxy_buffers 8 32k;
      proxy_pass http://127.0.0.1:8081;
    }
  }
}
"""
cache_config = r"""
$CONFIG['memcache.local'] = '\OC\Memcache\APCu';
$CONFIG['memcache.distributed'] = '\OC\Memcache\Redis';
$CONFIG['memcache.locking'] = '\OC\Memcache\Redis';
$CONFIG['filelocking.enabled'] = true;
$CONFIG['redis'] = ['host'=>'127.0.0.1','port'=>6379,'password'=>'','dbindex'=>0];
"""


def redis_calls(port=6379):
    with socket.create_connection(('127.0.0.1',port), timeout=4) as s:
        s.sendall(b'*2\r\n$4\r\nINFO\r\n$12\r\ncommandstats\r\n')
        with s.makefile('rb') as f:
            size = f.readline(64)
            check(size.startswith(b'$') and 0 < int(size[1:]) < 1024*1024, 'Redis INFO failed')
            stats = f.read(int(size[1:]))
    return sum(int(n) for n in re.findall(rb'cmdstat_(?:get|set|del|mget|setex|exists|eval|evalsha|incr|decr):calls=(\d+)', stats))


def request(path, expected):
    conn = http.client.HTTPConnection('127.0.0.1',8080,timeout=12)
    try:
        conn.request('GET',path,headers={'Host':host,'OCS-APIRequest':'true'} if path.startswith('/ocs/')
                     else {'Host':host})
        response = conn.getresponse()
        print(path.split('?')[0], 'HTTP', response.status, flush=True)
        check(response.status == expected, 'unexpected isolated HTTP response')
        return response.read(2*1024*1024)
    finally:
        conn.close()


@contextlib.contextmanager
def service(tmp, uid, image, name, port, mounts, args):
    ns = f'network:/proc/{os.getpid()}/ns/net'
    flags = ['--with-ns',ns,'--mount','type=tmpfs,dst=/tmp,options=nosuid:nodev:mode=1777']
    cmd = command(uid,image,name,flags+mounts,args)
    print('Starting isolated',image,flush=True)
    with tempfile.TemporaryFile(dir=tmp) as log, subprocess.Popen(
            cmd,stdin=subprocess.DEVNULL,stdout=log,stderr=log) as proc:
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    log.seek(0)
                    print('Startup diagnostics', diagnostic(log.read()),flush=True)
                    raise RuntimeError('service exited '+image)
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=1):
                        break
                except OSError:
                    time.sleep(0.15)
            else:
                raise RuntimeError('service not ready '+image)
            yield
        finally:
            for signal in ('SIGTERM','SIGKILL'):
                if proc.poll() is not None:
                    break
                subprocess.run(ctr+['tasks','kill','--signal',signal,name],
                               capture_output=True,timeout=10)
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    continue
            check(proc.poll() is not None,'temporary service did not exit')


# OPTIONAL_ACCEPTANCE
acceptance = False


def web_trial(tmp, base, mounts, html):
    with contextlib.ExitStack() as scope:
        pool = []
        if acceptance:
            nas_probe()
            for lib in ('datasets','models'):
                path = scope.enter_context(nas_subdir(lib))
                mounts = mounts + bind(path,'/'+lib)
            for _ in range(24):
                pool.append(scope.enter_context(socket.socket()))
        run_web(tmp,base,mounts,html,pool)


def run_web(tmp,base,mounts,html,pool):
    # Switch only the SSH helper process. Its standard streams and the ctr Unix socket remain usable.
    old = os.stat('/proc/self/ns/net').st_ino
    os.unshare(os.CLONE_NEWNET)
    check(os.stat('/proc/self/ns/net').st_ino != old, 'network isolation failed')
    run(['ip','link','set','lo','up'])
    check(socket.if_nameindex() == [(1,'lo')], 'unexpected network interface')
    print('Private network verified, loopback only',flush=True)
    with (html/'config/zzzzzz-lab-recovery.config.php').open('a') as f:
        f.write(cache_config)
    configs = tmp/'configs'
    configs.mkdir()
    for name, body in [('nginx.conf',proxy_conf),('apache.conf',apache_conf)]:
        path = configs/name
        path.write_text(body)
        path.chmod(0o444)
    configs.chmod(0o555)
    conf = bind(configs,'/trial-config')
    with contextlib.ExitStack() as stack:
        if acceptance:
            stack.enter_context(idp_path(pool))
            hosts = configs/'hosts'
            hosts.write_text('127.0.0.1 localhost\n192.168.1.205 idp.lab.apple1ab.site\n')
            hosts.chmod(0o444)
            mounts = mounts+bind(hosts,'/etc/hosts')
        stack.enter_context(service(tmp,'999:999',redis,base+'-redis',6379,[],
            ['redis-server','--bind','127.0.0.1','--port','6379','--dir','/tmp',
             '--save','','--appendonly','no']))
        before = redis_calls()
        stack.enter_context(service(tmp,'99:99',nc,base+'-apache',8081, mounts+conf,
            ['/usr/sbin/apache2','-DFOREGROUND','-f','/trial-config/apache.conf']))
        stack.enter_context(service(tmp,'101:101',nginx,base+'-proxy',8080,conf,
            ['nginx','-c','/trial-config/nginx.conf']))
        status = json.loads(request('/status.php',200))
        check(status['installed'] and not status['maintenance'] and not status['needsDbUpgrade']
              and status['versionstring']=='34.0.6','unexpected HTTP status document')
        login = request('/login?direct=1',200)
        check(b'html' in login.lower() and b'nextcloud' in login.lower(),'unexpected login page')
        request('/ocs/v2.php/cloud/user?format=json',401)
        calls = redis_calls()-before
        print('Redis data commands during Web checks',calls,flush=True)
        check(calls > 0, 'Redis use not confirmed')
        if acceptance:
            signed_checks()
    print('PASS isolated nginx, Apache, Redis, status, login and anonymous denial',flush=True)


def trial(tmp, web=False):
    print('Receiving authenticated database, application and files in tmpfs', flush=True)
    receive(sys.stdin.buffer, tmp)
    html = tmp/'_data'
    data = tmp/'store'
    data.mkdir()
    unpack(tmp/'app', tmp, {'_data'})
    (tmp/'app').unlink()
    check(unpack(tmp/'files', data, {'nextcloud-data','archive','inbox','review','manifests'}) == 565,
          'file count changed')
    (tmp/'files').unlink()
    check((html/'config/config.php').is_file() and (html/'occ').is_file() and
          any((data/'nextcloud-data'/name).is_file() for name in ('.ocdata','.ncdata')),
          'missing application or data marker')
    with (html/'config/zzzzzz-lab-recovery.config.php').open('x') as f:
        f.write(override)
    for tree in (html, data):
        for item in [tree, *tree.rglob('*')]:
            os.chown(item, 99, 99, follow_symlinks=False)
    db = tmp/'postgres'
    db.mkdir()
    (db/'socket').mkdir()
    (tmp/'db').rename(db/'input')
    for item in (db, db/'socket', db/'input'):
        os.chown(item, 70, 70)
    (db/'socket').chmod(0o755)
    suffix = secrets.token_hex(6)
    base = 'nc-check-'+suffix
    print('Restoring PG16 on private socket', flush=True)
    server = command('70:70',pg,base+'-db',bind(db,'/trial','rw'),['/bin/sh','-ec',db_script])
    with tempfile.TemporaryFile(dir=tmp) as log, subprocess.Popen(
            server, stdin=subprocess.DEVNULL, stdout=log, stderr=log) as proc:
        try:
            for _ in range(100):
                if (db/'counts').exists() and len((db/'counts').read_text().splitlines()) >= 5:
                    break
                if proc.poll() is not None:
                    log.seek(0)
                    step = db/'step'
                    stage = step.read_text().strip() if step.is_file() else 'container'
                    allowed = {'missing-initdb','missing-pg_ctl','missing-pg_restore','missing-psql',
                               'missing-input','initdb','start','restore','counts','container'}
                    print('PG16 step', stage if stage in allowed else 'unknown',
                          'exit', proc.returncode, 'diagnostics', diagnostic(log.read()), flush=True)
                    raise RuntimeError('PG16 isolated restore exited')
                time.sleep(1)
            check((db/'counts').read_text().split() == ['145','5','16','31','560'], 'DB counts differ')
            print('PASS PG16 restored, five counts match. Checking Nextcloud CLI', flush=True)
            web_mounts = (['--env','PGHOST=/trial/socket']+bind(html,'/var/www/html','rw')+
                          bind(data,'/archive-store','rw')+bind(db/'socket','/trial/socket'))
            mounts = web_mounts+['--mount','type=tmpfs,dst=/tmp,options=nosuid:nodev:mode=1777']
            def occ(action):
                print('Checking',action,flush=True)
                args = ['php','-d','apc.enable_cli=1','/var/www/html/occ',action,'--output=json']
                raw = run(command('99:99',nc,base+'-'+action.replace(':','-'),mounts,args),45)
                return json.loads(raw)
            status = occ('status')
            check(status['installed'] and status['versionstring'] == '34.0.6' and not
                  (status['maintenance'] or status['needsDbUpgrade']), 'unexpected Nextcloud status')
            apps = occ('app:list')['enabled']
            check({'user_oidc','files_external','groupfolders'} <= apps.keys(), 'missing apps')
            users = occ('user:list')
            check(len(users) >= 5, 'missing users')
            print('PASS Nextcloud',status['versionstring'],'required apps enabled, accounts',len(users),
                  'files restored 565',flush=True)
            if web:
                web_trial(tmp, base, web_mounts, html)
        finally:
            (db/'stop').touch()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                subprocess.run(ctr+['tasks','kill','--signal','SIGKILL',base+'-db'],check=False)
                proc.wait(timeout=15)
        check(proc.returncode == 0, 'PG16 cleanup failed')


def main(web=False):
    check(os.geteuid() == 0 and os.uname().nodename == 'lab-control-02' and
          Path('/etc/machine-id').read_text().strip() == '06ad7c7d67d14b999bf0a196f0142435',
          'unexpected target')
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0,0))
    check(run(['findmnt','-n','-T','/dev/shm','-o','FSTYPE']).strip() == b'tmpfs'
          and shutil.disk_usage('/dev/shm').free > 4096*mib, 'insufficient tmpfs')
    check(not Path('/proc/swaps').read_text().splitlines()[1:], 'swap active')
    if web:
        roots.update(web_roots)
    prepare()
    with tempfile.TemporaryDirectory(dir='/dev/shm',prefix='cloud-trial-') as path:
        if web:
            trial(Path(path), web=True)
        else:
            trial(Path(path))
    print('PASS temporary tree removed. No gateway, live database or NAS mount changes.')


if __name__ == '__main__':
    try:
        acceptance = sys.argv[1:] == ['--accept']
        main(acceptance or sys.argv[1:] == ['--web'])
    except Exception as exc:
        import traceback
        lines = [frame.lineno for frame in traceback.extract_tb(exc.__traceback__) if frame.filename=='<string>']
        print('Isolated trial incomplete', lines, str(exc) if type(exc) == RuntimeError else type(exc).__name__)
        sys.exit(1)
