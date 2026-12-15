"""Switch only the four public lab host patterns. Keep the old gateway for pinned clients."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

path=Path('/etc/lab-net/dnsmasq.conf')
saved=path.with_name('dnsmasq.before-edge02')
old,new='192.168.1.205','192.168.1.206'
domain='.lab.apple1ab.site'
keys=['coder','idp','cloud','apps']
urls=[('coder','/lab/'),('idp','/realms/lab-candidate/.well-known/openid-configuration'),
      ('cloud','/status.php'),('coder','/healthz')]


def check(ok,msg):
    if not ok:
        raise RuntimeError(msg)


def render(raw):
    check(raw.splitlines().count('address=/lab.apple1ab.site/'+old)==1 and
          all('address=/'+h+domain+'/' not in raw for h in keys),'unexpected zone')
    return raw.rstrip()+'\n'+''.join('address=/'+h+domain+'/'+new+'\n' for h in keys)


def web(ip):
    for label,suffix in urls:
        host=label+domain
        r=subprocess.check_output(['curl','-fsS','--max-time','8','--noproxy','*','--resolve',host+':443:'+ip,
                                   '-o','/dev/null','-w','%{http_code}','https://'+host+suffix])
        check(r==b'200','gateway check failed '+host)


def dns(ip):
    for h in ['coder','cloud','idp','check.apps','unchanged-zone-check']:
        result=subprocess.check_output(['dig','+time=2','+tries=1','+short','@'+old,h+domain,'A'],text=True).split()
        check(result==[old if h=='unchanged-zone-check' else ip],'DNS failed '+h)


def replace(raw):
    with tempfile.NamedTemporaryFile(dir=path.parent,mode='w',delete=False) as f:
        f.write(raw)
        os.fchown(f.fileno(),0,path.stat().st_gid)
        os.fchmod(f.fileno(),path.stat().st_mode&0o777)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)
    subprocess.run(['dnsmasq','--test'],check=True)
    subprocess.run(['systemctl','restart','dnsmasq'],timeout=30,check=True)
    subprocess.run(['resolvectl','flush-caches'],check=True)


def main(reverse):
    check(os.getuid()==0 and os.uname().nodename=='lab-control-01' and
          path.resolve()==path and path.stat().st_uid==0,'host guard')
    os.umask(0o077)
    raw=path.read_text()
    before,after=(new,old) if reverse else (old,new)
    web(after)
    if reverse:
        desired=saved.read_text()
        check(render(desired)==raw,'changed since switch')
    else:
        dns(old)
        web(old)
        desired=render(raw)
        if saved.exists():
            check(saved.read_text()==raw,'old backup differs')
        else:
            with saved.open('x') as f:
                f.write(raw)
        subprocess.run(['dnsmasq','--test','--conf-file=-'],input=desired.encode(),check=True)
    try:
        replace(desired)
        dns(after)
        web(after)
    except BaseException:
        replace(raw)
        dns(before)
        raise
    print('PASS lab Web names and TLS',after,'remaining lab zone',old)


if __name__=='__main__':
    check(sys.argv[1:] in (['--apply'],['--rollback']),'choose --apply or --rollback')
    main(sys.argv[1]=='--rollback')
