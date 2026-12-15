"""02-only: immutable Kubernetes image aliases and initially read-only NAS units."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

images = {
 'docker.io/library/nextcloud:stable-apache-nas99': (
 'sha256:401a8e736e0dd1b492bd803abbdadac2a012066497992c248c5520b3fa602a0d',
 'sha256:401a8e736e0dd1b492bd803abbdadac2a012066497992c248c5520b3fa602a0d','app'),
 'docker.io/library/postgres:16-alpine': (
 'sha256:f2f98726820d0342055351c6e9d36e705f5bfffb3dd53ff556325114b08afb6d',
 'sha256:9d9e487c1bd6413c52ccb3c02f46c8e37fa1e1d1a32a84519eb4e68d0ad1da30','db'),
 'docker.io/library/redis:7-alpine': (
 'sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe',
 'sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446','redis'),
 'docker.io/library/nginx:1.27-alpine': (
 'sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10',
 'sha256:62223d644fa234c3a1cc785ee14242ec47a77364226f1c811d2f669f96dc2ac8','web')}
ctr = ['/usr/bin/ctr','-n']
base = Path('/var/lib/lab-platform-02/cloud-nas')
names = ('datasets','models','research-archive')


def check(ok,msg):
    if not ok:
        raise RuntimeError(msg)


def out(*args):
    return subprocess.check_output(args,text=True,timeout=90).strip()


def alias(role,digest):
    return 'localhost/lab-cloud-'+role+':'+digest[7:31]


def cache(ns):
    return {r[0]:r[2] for r in (line.split() for line in
            out(*ctr,ns,'images','list').splitlines()) if len(r)>=3}


def content(digest):
    raw = subprocess.check_output(ctr+['lab-cloud-stage','content','get',digest],timeout=20)
    check('sha256:'+hashlib.sha256(raw).hexdigest()==digest,'manifest content mismatch')
    return raw


def add(tar,name,raw):
    item=tarfile.TarInfo(name)
    item.size=len(raw)
    tar.addfile(item,io.BytesIO(raw))


def stage():
    current=cache('k8s.io')
    source=cache('lab-cloud-stage')
    for ref,(root,digest,role) in images.items():
        name=alias(role,digest)
        check(source.get(ref)==root and current.get(name,digest)==digest,'image drift '+role)
        if name in current:
            print('Cached',name,flush=True)
            continue
        # Preserve the verified platform manifest bytes, without unrelated index entries.
        raw=content(digest)
        manifest=json.loads(raw)
        desc={'mediaType':manifest.get('mediaType','application/vnd.oci.image.manifest.v1+json'),'size':len(raw),'digest':digest,
              'platform':{'os':'linux','architecture':'amd64'},
              'annotations':{'io.containerd.image.name':name,
                             'org.opencontainers.image.ref.name':name.split(':')[-1]}}
        config=content(manifest['config']['digest'])
        check(json.loads(config)['architecture']=='amd64' and json.loads(config)['os']=='linux',
              'unexpected architecture')
        with tempfile.TemporaryDirectory(dir='/var/lib/lab-platform-02') as folder:
            path=Path(folder)/'image.tar'
            with tarfile.open(path,'w') as tar:
                add(tar,'oci-layout',b'{"imageLayoutVersion":"1.0.0"}')
                add(tar,'index.json',json.dumps({'schemaVersion':2,'manifests':[desc]}).encode())
                add(tar,'blobs/sha256/'+digest[7:],raw)
                add(tar,'blobs/sha256/'+manifest['config']['digest'][7:],config)
                seen=set()
                for layer in manifest['layers']:
                    key=layer['digest']
                    if key in seen:
                        continue
                    seen.add(key)
                    item=tarfile.TarInfo('blobs/sha256/'+key[7:])
                    item.size=layer['size']
                    with subprocess.Popen(ctr+['lab-cloud-stage','content','get',key],
                                          stdout=subprocess.PIPE) as reader:
                        with reader.stdout:
                            tar.addfile(item,reader.stdout)
                        check(reader.wait()==0,'layer read failed')
            subprocess.run(ctr+['k8s.io','images','import','--local','--platform','linux/amd64',str(path)],
                           check=True,timeout=240)
        check(cache('k8s.io').get(name)==digest,'import digest mismatch '+role)
        print('Verified',name,flush=True)


def unit(name):
    check(name in names,'unapproved NAS path')
    return f"""[Unit]
Description=Nextcloud read-only NAS {name}
After=network-online.target
Wants=network-online.target

[Mount]
What=192.168.1.201:/nas/{name}
Where={base/name}
Type=nfs4
Options=ro,nosuid,nodev,noexec,vers=4.2,proto=tcp,addr=192.168.1.201,hard,timeo=600,retrans=2
TimeoutSec=60
DirectoryMode=0700

[Install]
WantedBy=remote-fs.target
"""


def mounts(unit_dir=Path('/etc/systemd/system')):
    base.mkdir(mode=0o700,exist_ok=True)
    check(base.resolve()==base and base.stat().st_uid==0 and not base.stat().st_mode&0o077,
          'unsafe parent')
    units={}
    created={}
    started=[]
    try:
        for name in names:
            path=base/name
            label=out('systemd-escape','-p','--suffix=mount',str(path))
            file=unit_dir/label
            units[name]=file
            check(not path.is_symlink() and not file.is_symlink(),'unexpected symlink')
            if file.exists():
                check(file.read_text()==unit(name) and file.stat().st_uid==0,'existing unit differs')
            else:
                check(not path.is_mount() and not out('systemctl','show',label,'-p','FragmentPath','--value'),
                      'existing mount or unit')
                with file.open('x') as f:
                    created[file]=unit(name)
                    f.write(unit(name))
                file.chmod(0o644)
            if not path.is_mount():
                path.mkdir(mode=0o700,exist_ok=True)
                check(not any(path.iterdir()),'mount would hide files')
        subprocess.run(['systemd-analyze','verify',*units.values()],check=True,timeout=45)
        subprocess.run(['systemctl','daemon-reload'],check=True)
        for name,file in units.items():
            path=base/name
            if not path.is_mount():
                started.append(file.name)
                subprocess.run(['systemctl','start',file.name],check=True,timeout=90)
            row=out('findmnt','-n','-M',str(path),'-o','SOURCE,FSTYPE,OPTIONS').split()
            check(row[:2]==['192.168.1.201:/nas/'+name,'nfs4'] and
                  {'ro','hard','nosuid','nodev','noexec'} <= set(row[2].split(',')),
                  'unexpected mount '+name)
            check(path.stat().st_uid==99,'unexpected owner '+name)
            print('PASS active read-only mount',name,flush=True)
    except BaseException:
        for label in reversed(started):
            subprocess.run(['systemctl','stop',label],check=False,timeout=90)
        for file,body in created.items():
            if file.read_text() in ('',body):
                file.unlink()
        subprocess.run(['systemctl','daemon-reload'],check=False)
        raise


def main():
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-02' and
          Path('/etc/machine-id').read_text().strip()=='06ad7c7d67d14b999bf0a196f0142435',
          'unexpected host')
    parent=base.parent
    check(parent.resolve()==parent and parent.stat().st_uid==0 and not parent.stat().st_mode&0o022,
          'unsafe storage parent')
    os.umask(0o077)
    pid=['systemctl','show','containerd','kubelet','-p','MainPID','--value']
    before=out(*pid)
    stage()
    mounts()
    check(out(*pid)==before,'runtime PID changed')
    print('PASS read-only staging, no boot enablement or production cutover')


if __name__=='__main__':
    main()
