"""02 only. Replace the staging hosts line with routed lab DNS and verify rollback."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import time

hosts=Path('/etc/hosts')
original=Path('/var/backups/lab-cloud-02-hosts-8b78d7cba254aecf')
conf=Path('/etc/systemd/resolved.conf.d/60-lab-portal.conf')
body='[Resolve]\nDNS=192.168.1.205\nDomains=~lab.apple1ab.site\n'
marker='192.168.1.205 coder.lab.apple1ab.site cloud.lab.apple1ab.site idp.lab.apple1ab.site # lab-cloud-02-stage'


def check(ok,msg):
    if not ok:
        raise RuntimeError(msg)


def out(*args):
    return subprocess.check_output(args,text=True,timeout=20).strip()


def replace(data):
    with tempfile.NamedTemporaryFile(dir=hosts.parent,delete=False) as tmp:
        tmp.write(data)
        os.fchmod(tmp.fileno(),hosts.stat().st_mode&0o777)
        os.fchown(tmp.fileno(),0,hosts.stat().st_gid)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name,hosts)


def verify():
    for label in ['coder','idp','cloud','trial-'+secrets.token_hex(4)+'.apps']:
        name=label+'.lab.apple1ab.site'
        check({line.split()[0] for line in out('getent','ahostsv4',name).splitlines()}=={'192.168.1.205'},
              'DNS mismatch '+name)
        print('PASS resolved',name)
    for host,path in [('coder','/lab/'),('cloud','/status.php'),
                      ('idp','/realms/lab-candidate/.well-known/openid-configuration')]:
        code=out('curl','--noproxy','*','-sS','--max-time','8','-o','/dev/null','-w','%{http_code}',
                 'https://'+host+'.lab.apple1ab.site'+path)
        check(code=='200','HTTPS failed '+host)
    check(out('getent','ahostsv4','archive.ubuntu.com'),'general DNS failed')


def main():
    check(os.geteuid()==0 and socket.gethostname()=='lab-control-02' and
          Path('/etc/machine-id').read_text().strip()=='06ad7c7d67d14b999bf0a196f0142435','wrong host')
    check(not hosts.is_symlink() and hosts.stat().st_uid==0 and not original.is_symlink() and
          original.stat().st_uid==0 and not os.path.lexists(conf),'unexpected system config')
    saved=hosts.read_bytes()
    old=original.read_bytes()
    check(old.rstrip()+b'\n'+marker.encode()+b'\n'==saved,'hosts changed')
    check(out('systemctl','is-active','systemd-resolved')=='active' and
          Path('/etc/resolv.conf').resolve()==Path('/run/systemd/resolve/stub-resolv.conf'),'unexpected resolver')
    check(out('dig','+short','@192.168.1.205','probe.apps.lab.apple1ab.site')=='192.168.1.205','zone unavailable')
    pid=['systemctl','show','containerd','kubelet','-p','MainPID','--value']
    before=out(*pid)
    conf.parent.mkdir(mode=0o755,exist_ok=True)
    check(conf.parent.resolve()==conf.parent and not conf.parent.stat().st_mode&0o022,'unsafe drop-in path')
    changed=False
    with conf.open('x') as f:
        f.write(body)
    try:
        out('systemctl','restart','systemd-resolved')
        check('~lab.apple1ab.site' in out('resolvectl','domain'),'missing route')
        verify()
        check(hosts.read_bytes()==saved,'hosts changed during checks')
        replace(old)
        changed=True
        out('resolvectl','flush-caches')
        time.sleep(1)
        verify()
        check(out(*pid)==before,'node service changed')
    except BaseException:
        if changed and hosts.read_bytes()==old:
            replace(saved)
        if conf.read_text()==body:
            conf.unlink()
        out('systemctl','restart','systemd-resolved')
        raise
    print('PASS 02 split DNS, HTTPS and normal resolver. Staging hosts line retired.')


if __name__=='__main__':
    main()
