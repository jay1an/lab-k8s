"""Invoked over the verified SSH connection by cloud_node.py. No service cutover."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile

ip = '192.168.1.205'
paths = {'coder.lab.apple1ab.site': '/healthz', 'cloud.lab.apple1ab.site': '/status.php',
         'idp.lab.apple1ab.site': '/realms/lab-candidate/.well-known/openid-configuration'}


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def get(*cmd):
    return subprocess.check_output(cmd, text=True, timeout=60).strip()


def check_web(pin):
    for host, path in paths.items():
        args = ['--resolve', host+':443:'+ip] if pin else []
        status = get('curl', '--noproxy', '*', '--max-time', '10', '-sS', '-o', '/dev/null',
                     '-w', '%{remote_ip} %{http_code}', *args, 'https://'+host+path)
        print(host, status, flush=True)
        require(status == ip+' 200', 'unexpected gateway response')


def hosts_update(original, missing):
    for line in original.splitlines():
        fields = line.partition('#')[0].lower().split()
        require(not set(fields[1:]).intersection(missing), 'existing hosts entry conflicts')
    return original.rstrip('\n')+'\n'+ip+' '+' '.join(missing)+' # lab-cloud-02-stage\n'


def gateway():
    check_web(True)
    missing = []
    for host in paths:
        try:
            result = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except socket.gaierror:
            missing.append(host)
        else:
            require({x[4][0] for x in result} == {ip}, 'unexpected DNS result')
    if not missing:
        check_web(False)
        return
    hosts = Path('/etc/hosts')
    original = hosts.read_text()
    updated = hosts_update(original, missing)
    backup = Path('/var/backups/lab-cloud-02-hosts-'+hashlib.sha256(original.encode()).hexdigest()[:16])
    if not backup.exists():
        with backup.open('x') as f:
            f.write(original)
    require(backup.read_text() == original and hosts.read_text() == original, 'hosts changed')
    print('Temporary host mapping, original saved at', backup, flush=True)
    try:
        hosts.write_text(updated)
        check_web(False)
    except BaseException:
        hosts.write_text(original)
        raise


ctr = ['/usr/bin/ctr', '-n', 'lab-cloud-stage']


def import_images(digest, token):
    require(re.fullmatch('[0-9a-f]{48}', token), 'invalid transfer name')
    require(re.fullmatch('[0-9a-f]{64}', digest), 'invalid digest')
    fd = os.open('/tmp/cloud02-'+token+'.tar', os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode) and st.st_uid == int(os.environ['SUDO_UID'])
                and st.st_mode & 0o077 == 0, 'unexpected transfer file')
        require(hashlib.file_digest(stream, 'sha256').hexdigest() == digest, 'transfer changed')
        stream.seek(0)
        subprocess.run(ctr+['images','import','--local','--no-unpack','--platform','linux/amd64','-'],
                       stdin=stream, check=True)


def read_object(digest):
    require(re.fullmatch('sha256:[0-9a-f]{64}', digest), 'invalid content address')
    raw = subprocess.check_output(ctr+['content', 'get', digest], timeout=60)
    require('sha256:'+hashlib.sha256(raw).hexdigest() == digest, 'corrupt content '+digest)
    return json.loads(raw)


def verify_image(tag, source, root, available):
    manifest = root
    obj = read_object(root)
    if 'manifests' in obj:
        choices = [m['digest'] for m in obj['manifests']
                   if m.get('platform', {}).get('architecture') == 'amd64'
                   and m['platform'].get('os') == 'linux']
        require(len(choices) == 1, 'missing or ambiguous linux/amd64 manifest: '+tag)
        manifest = choices[0]
        obj = read_object(manifest)
    config = obj['config']['digest']
    print(tag, '01 ID', source['id'], '02 root', root, 'manifest', manifest,
          '01 config', source['config'], '02 config', config, flush=True)
    require(config == source['config'], 'config mismatch: '+tag)
    image = read_object(config)
    require((image.get('os'), image.get('architecture')) == ('linux', 'amd64'),
            'platform mismatch: '+tag)
    require(len(obj['layers']) == len(image['rootfs']['diff_ids']) and
            all(layer['digest'] in available for layer in obj['layers']), 'missing layers: '+tag)
    print('Verified', tag, manifest, flush=True)


def images(digest, expected, token):
    if digest != 'cached':
        import_images(digest, token)
    refs = {row[0]: row[2] for row in (s.split() for s in get(*ctr,'images','list').splitlines())
            if len(row) >= 3}
    available = set(get(*ctr, 'content', 'list', '-q').splitlines())
    for tag, source in expected.items():
        root = refs.get('docker.io/library/'+tag, refs.get(tag))
        require(root, 'missing '+tag)
        verify_image(tag, source, root, available)


def nfs():
    # Kernel NFSv4 mount with explicit server address. Only this private namespace sees it.
    with tempfile.TemporaryDirectory(dir='/run') as tmp:
        for name in ('research-archive', 'datasets', 'models'):
            src = '192.168.1.201:/nas/'+name
            options = 'ro,nosuid,nodev,noexec,vers=4.2,proto=tcp,addr=192.168.1.201,soft,timeo=30,retrans=1'
            subprocess.run(['mount','-i','-t','nfs4','-o',options,src,tmp],check=True,timeout=35)
            try:
                require('ro' in get('findmnt','-n','-M',tmp,'-o','OPTIONS').split(','), 'not read-only')
                for part in (['nextcloud-data','archive'] if name == 'research-archive' else ['.']):
                    path = Path(tmp)/part
                    require(not path.is_symlink() and path.is_dir() and path.stat().st_uid == 99,
                            'unexpected NAS directory or owner')
                    subprocess.run(['setpriv','--reuid=99','--regid=99','--clear-groups',
                                    '/usr/bin/test','-r',str(path)],check=True)
                print('PASS read-only NAS', name, flush=True)
            finally:
                subprocess.run(['umount',tmp],check=True)


if __name__ == '__main__':
    require(os.geteuid() == 0 and socket.gethostname().split('.')[0] == 'lab-control-02'
            and Path('/etc/machine-id').read_text().strip() == '06ad7c7d67d14b999bf0a196f0142435',
            'wrong target')
    os.umask(0o077)
    before = get('systemctl','show','containerd','kubelet','-p','MainPID','--value')
    images(sys.argv[1], json.loads(sys.argv[2]), sys.argv[3])
    gateway()
    print('NFS helper installed', bool(shutil.which('mount.nfs')))
    os.unshare(os.CLONE_NEWNS)
    subprocess.run(['mount','--make-rprivate','/'], check=True)
    nfs()
    require(before == get('systemctl','show','containerd','kubelet','-p','MainPID','--value'),
            'runtime PID changed')
    print('PASS staged only. No live services switched.')
