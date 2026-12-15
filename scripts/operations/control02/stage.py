"""Stage immutable platform images and Coder binaries. No traffic, PVC or database switch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import tempfile

here=Path(__file__).resolve().parent
check=runpy.run_path(str(here.parent/'platform-backup/check.py'))['check']
target='lab-control-02'
pack=Path('/data/lab-candidate-r8/runtime-pack')
images={
 'lab-coder-official':'ghcr.io/coder/coder@sha256:16d20b8bdda73cda5eb5f00d3992dc1a18f797f41422099761a798756dfdcc74',
 'lab-idp-candidate':'localhost/lab-keycloak@sha256:111d57b9d6704a9e70678213ca1d39da99ff3e5f1d856eb3fe982e91171d2f0c',
 'lab-policy':'localhost/lab-policy@sha256:ecdae6a84acf58fe4e312b0f31de3a3e9a31d1c5211856b5a765d5fc2d1b3238',
 'lab-portal-candidate':'localhost/lab-portal@sha256:4fb5a70c19487a77303c7d109ef765eac18b6a933f066c3983bd7b84e05cdf25',
 'lab-resources':'localhost/lab-resources@sha256:47753f55e43afef620969d85ef41d82cdaef2e752e5a7e9e22206c54ca575574'}
sudo=['sudo','-n']
ctr=sudo+['/usr/bin/ctr','-n','k8s.io','images']


def require(condition,reason):
    if not condition:
        raise RuntimeError(reason)


def out(cmd,**kw):
    return subprocess.check_output(cmd,text=True,timeout=600,**kw).strip()


def preflight():
    require(os.uname().nodename=='lab-control-01' and os.getuid()==1000,'Run as operator on 01')
    check()
    node=json.loads(out(['kubectl','get','node',target,'-o','json']))
    require(node['status']['nodeInfo']['machineID']=='06ad7c7d67d14b999bf0a196f0142435' and
            node['spec'].get('unschedulable') and any(c['type']=='Ready' and c['status']=='True'
            for c in node['status']['conditions']),'02 not the expected reserved node')
    require(any('public.ecr.aws/docker/library/postgres@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42' in i['names']
                for i in node['status']['images']),'02 needs PostgreSQL rehearsal')
    pods=json.loads(out(['kubectl','get','pods','-A','-o','json']))['items']
    for ns,image in images.items():
        require(any(p['metadata']['namespace']==ns and p['spec'].get('nodeName') in ('lab-control-01',target) and p['status']['phase']=='Running' and
                any(c['image']==image for c in p['spec']['containers']) for p in pods),'source changed: '+ns)
    for f in [pack,*pack.rglob('*')]:
        require(not f.is_symlink() and (f.is_dir() or f.is_file()) and f.stat().st_uid==0 and not f.stat().st_mode&0o022,'unexpected runtime pack')
    out(['sha256sum','--quiet','-c','SHA256SUMS'],cwd=pack)
    print('PASS 02 reserved, database image cached, five live image references and Coder runtime verified',flush=True)


def pipe(src,dst):
    with subprocess.Popen(src,stdout=subprocess.PIPE) as producer:
        with subprocess.Popen(dst,stdin=producer.stdout) as consumer:
            producer.stdout.close()
            require(consumer.wait()==0,'target transfer failed')
        require(producer.wait()==0,'source transfer failed')


def repair_aliases(remote):
    # CRI canonicalizes short import aliases. Keep both spellings for existing cached images.
    listing=out(remote(*ctr,'list'))
    refs={row[0]:row[2] for row in (line.split() for line in listing.splitlines()) if len(row)>=3}
    for ref in images.values():
        digest=ref.split('@')[1]
        require(refs.get(ref)==digest,'pinned image digest mismatch')
        for alias,value in refs.items():
            if not re.fullmatch(r'import-\d{4}-\d{2}-\d{2}@'+digest,alias):
                continue
            name='docker.io/library/'+alias
            require(value==digest and refs.get(name,digest)==digest,'conflicting image alias')
            if name not in refs:
                out(remote(*ctr,'tag','--local',ref,name))
                print('Added canonical containerd alias',ref.split('@')[0],flush=True)
    require(set(images.values())<=set(out(remote(*ctr,'list','-q')).splitlines()),'pinned reference lost')


def transfer(ssh):
    def remote(*args):
        return ssh+[shlex.join(args)]
    identity=out(remote('cat','/etc/machine-id'))
    require(identity=='06ad7c7d67d14b999bf0a196f0142435' and out(remote('hostname'))==target,'unexpected SSH host')
    out(remote('sudo','-n','true'))
    free=int(out(remote('df','-B1','--output=avail','/var/lib')).splitlines()[-1])
    require(free>40*1024**3,'insufficient free space on 02')
    cached=set(out(remote(*ctr,'list','-q')).splitlines())
    todo=[ref for ref in images.values() if ref not in cached]
    if todo:
        available=set(out(ctr+['list','-q']).splitlines())
        require(set(todo)<=available,'pinned references not present in 01 containerd')
        tmp=out(sudo+['mktemp','-d','/var/tmp/lab02-export.XXXXXXXX'])
        require(re.fullmatch('/var/tmp/lab02-export[.][a-zA-Z0-9]{8}',tmp),'invalid export directory')
        bundle=tmp+'/app.tar'
        try:
            print('Exporting',len(todo),'pinned images',flush=True)
            out(ctr+['export','--local','--platform','linux/amd64','--skip-manifest-json',bundle,*todo])
            pipe(sudo+['cat',bundle],remote(*ctr,'import','--local','--platform','linux/amd64','--digests','--skip-digest-for-named','-'))
        finally:
            out(sudo+['rm','-f','--',bundle])
            out(sudo+['rmdir',tmp])
    present=set(out(remote(*ctr,'list','-q')).splitlines())
    require(set(images.values())<=present,'02 image cache incomplete')
    repair_aliases(remote)
    print('PASS five pinned images on 02',flush=True)
    parent='/var/lib/lab-platform-02'
    final=parent+'/runtime-pack'
    out(remote('sudo','-n','install','-d','-o','root','-g','root','-m','0755',parent))
    script='''set -eu
cd /var/lib/lab-platform-02
test "$(pwd -P)" = /var/lib/lab-platform-02
test ! -L runtime-pack
if test -e runtime-pack; then
  cd runtime-pack
  sha256sum --quiet -c SHA256SUMS
  exit 0
fi
echo absent'''
    if out(remote('sudo','-n','bash','-c',script))=='absent':
        unpack='''set -eu
cd /var/lib/lab-platform-02
tmp=$(mktemp -d .stage.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
tar --no-same-owner -xf - -C "$tmp"
(cd "$tmp"; sha256sum --quiet -c SHA256SUMS)
chmod 0555 "$tmp"
mv -Tn "$tmp" runtime-pack
'''
        pipe(['tar','-C',str(pack),'-cf','-','.'],remote('sudo','-n','bash','-c',unpack))
    inventory='find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum'
    local=out(['bash','-ec',inventory],cwd=pack)
    actual=out(remote('bash','-ec','cd '+final+'; '+inventory))
    require(actual==local,'02 runtime mismatch')
    print('PASS all runtime file digests match. No cutover.')


def main(apply):
    preflight()
    if not apply:
        return
    subprocess.run(['sudo','-v'],check=True)
    with tempfile.TemporaryDirectory(prefix='lab02-ssh-') as tmp:
        opt=['ssh','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10','-S',tmp+'/master']
        host='jay1an@192.168.1.206'
        subprocess.run(opt+['-MNf',host],check=True)
        try:
            transfer(opt+['-o','BatchMode=yes',host])
        finally:
            subprocess.run(opt+['-O','exit',host],check=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    main(parser.parse_args().apply)
