"""Send only the two gateway certificates. Check issuer, SAN and key before atomic rotation."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

store=Path('/var/lib/lab-edge-tls')
sources={'lab':('/etc/lab-portal/certs/lab-apple1ab-fullchain.pem','/etc/lab-portal/certs/lab-apple1ab-key.pem'),
         'cloud':('/opt/lab-portal/nextcloud-tls/chain.pem','/opt/lab-portal/nextcloud-tls/key.pem')}
names={'lab':['coder','idp','check.apps'],'cloud':['cloud']}


def check(ok):
    if not ok:
        raise RuntimeError('TLS validation failed')


def run(*cmd):
    return subprocess.check_output(cmd,stderr=subprocess.DEVNULL,timeout=20)


def bundle():
    check(os.uname().nodename=='lab-control-01' and os.getuid()==0)
    obj={}
    for n,(crt,key) in sources.items():
        for ext,path in [('crt',crt),('key',key)]:
            p=Path(path)
            check(p.is_file() and p.stat().st_uid==0 and p.stat().st_size<32768)
            obj[n+'.'+ext]=p.read_text()
    return json.dumps(obj,sort_keys=True).encode()


def receive(data):
    check(os.uname().nodename=='lab-control-02' and 0<len(data)<65536)
    obj=json.loads(data)
    check(set(obj)=={n+'.'+x for n in names for x in ('crt','key')})
    target=store/('cert-'+hashlib.sha256(data).hexdigest())
    link=store/'live'
    if link.is_symlink() and link.resolve()==target and target.is_dir():
        return
    with tempfile.TemporaryDirectory(dir=store) as d:
        path=Path(d)
        for name,text in obj.items():
            (path/name).write_text(text)
            (path/name).chmod(0o600)
        for name,prefixes in names.items():
            crt=path/(name+'.crt')
            key=path/(name+'.key')
            check(run('openssl','x509','-in',crt,'-pubkey','-noout')==run('openssl','pkey','-in',key,'-pubout'))
            run('openssl','x509','-checkend','86400','-in',crt,'-noout')
            for prefix in prefixes:
                run('openssl','verify','-purpose','sslserver','-verify_hostname',prefix+'.lab.apple1ab.site',
                    '-untrusted',crt,crt)
        if not target.exists():
            shutil.copytree(path,target)
        check(all((target/name).read_text()==text for name,text in obj.items()))
        tmp=path/'switch'
        tmp.symlink_to(target)
        os.replace(tmp,link)
        (store/'changed').touch()


if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['receive']:
        receive(sys.stdin.buffer.read(65536))
    else:
        raise SystemExit(2)
