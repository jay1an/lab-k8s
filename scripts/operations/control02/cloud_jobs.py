"""Render offline 01 job candidates. Never edit active units or run a production task."""
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

ops = 'system:serviceaccount:lab-cloud:cloud-jobs'
kubectl = ['/usr/bin/kubectl','--kubeconfig=/etc/kubernetes/admin.conf','--as='+ops,
           '--namespace=lab-cloud']
app = kubectl+['exec','cloud-0','-c','app','--']
occ = app+['php','/var/www/html/occ']
db = kubectl+['exec','cloud-0','-c','db','--']
scripts = Path('/opt/research-archive/scripts')
publisher = Path('/usr/local/lib/lab-library-r45/operator.py')
digests = {'archive-watch':'92f425ea56308208','backup':'a3643b240dda8a9a',
           'verify-archive':'0637556b5c34cf6a','security-report':'c16a084c744d5a6e'}
operator_digest = '3c4bcbfc8db6867b8ff62b7379ea3511a1e9c8db855b5c9f82f6c418612f7a35'


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def source(path,digest):
    check(not path.is_symlink() and path.is_file() and path.stat().st_uid==0
          and not path.stat().st_mode&0o022,'unsafe job file')
    data=path.read_bytes()
    check(hashlib.sha256(data).hexdigest().startswith(digest),'job version drift '+path.name)
    return data.decode()


def operator(text):
    check(hashlib.sha256(text.encode()).hexdigest()==operator_digest,'publisher drift')
    start=text.index('OCC = ')
    text=text[:start]+'OCC = '+repr(occ)+text[text.index('\n',start):]
    start=text.index('    mounts = json.loads')
    end=text.index('    require(run(*OCC',start)
    text=text[:start]+'''    current = {}
    for line in run(*OCC[:-2], 'cat', '/proc/self/mountinfo').splitlines():
        fields = line.split()
        where = fields[4]
        if where not in ('/archive-store/nextcloud-data','/archive-ro','/datasets','/models'):
            continue
        idx = fields.index('-')
        require(fields[idx+1]=='nfs4' and where not in current, 'Unexpected Nextcloud mounts')
        src = (fields[idx+2].rstrip('/')+'/'+fields[3].lstrip('/')).rstrip('/')
        current[where] = (src, 'rw' in fields[5].split(','))
    require(current.get('/archive-store/nextcloud-data') ==
            ('192.168.1.201:/nas/research-archive/nextcloud-data', True), 'Unexpected data bind')
    require(current.get('/archive-ro') ==
            ('192.168.1.201:/nas/research-archive/archive', False), 'Unexpected archive bind')
'''+text[end:]
    text=text.replace("current.get('/'+name)==(str(path),False)",
                      "current.get('/'+name)==('192.168.1.201:/nas/'+name,False)")
    compile(text,'operator.py','exec')
    return text


def archive_watch(text):
    # Only replace the invocation prefix. Keep quoting, locks, arguments and failure handling.
    pattern = (r'(?<![\w/-])(?:/usr/bin/)?docker[ \t]+exec[ \t]+'
               r'(?:(?:-i|-t|-it|--user[= ](?:99|www-data)|-u[ \t]+(?:99|www-data))[ \t]+)*'
               r'ra-app[ \t]+php[ \t]+(?:/var/www/html/)?occ(?=[ \t])')
    result,n=re.subn(pattern,lambda _:shlex.join(occ),text)
    check(n==3 and not re.search(r'\bdocker\s+exec\b',result),'archive invocation needs review')
    return result


def cron(text):
    lines=[line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith('#')]
    check(lines==['*/5 * * * * root docker exec -u www-data ra-app php /var/www/html/cron.php >/dev/null 2>&1'],
          'unexpected cron schedule')
    return '*/5 * * * * root /usr/bin/flock -n /run/lock/lab-cloud-cron.lock '+shlex.join(
        app+['php','/var/www/html/cron.php'])+' >/dev/null 2>&1\n'


def summarize(name,text):
    # Only emit known action words and line numbers, never arguments or environment values.
    allow = set('docker exec ra-db ra-app ra-web ra-redis php occ www-data 99 bash sh -c -u -i -t -it '
                'pg_dump pg_dumpall psql rsync tar config data compose cp rm logs inspect '
                'config:system:get status files:scan groupfolders:scan backup mkdir find exit '
                'if then else elif fi for do done while case esac echo printf set trap chmod chown '
                'gzip zstd sha256sum du mv date cd head tail sort wc grep awk sed curl '
                'pg_restore sudo env config.php volume nextcloud-data archive rsync'.split())
    for n,line in enumerate(text.splitlines(),1):
        if line.strip().startswith('#') or not line.strip():
            continue
        keys=[x for x in re.findall(r'[-a-zA-Z0-9.:_]+',line) if x in allow]
        if keys:
            print(name,n,' '.join(keys[:16]))


def render(folder):
    files={name:source(scripts/(name+'.sh'),value) for name,value in digests.items()}
    for name in ('archive-watch','backup','security-report'):
        summarize(name,files[name] if name!='archive-watch' else
                  '\n'*194+'\n'.join(files[name].splitlines()[194:]))
    rendered={'operator.py':operator(source(publisher,operator_digest)),
              'research-archive.cron':cron(Path('/etc/cron.d/research-archive').read_text()),
              'archive-watch.sh':archive_watch(files['archive-watch'])}
    for name,body in rendered.items():
        (folder/name).write_text(body)
    subprocess.run(['/usr/bin/bash','-n',str(folder/'archive-watch.sh')],check=True,
                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    print('PASS inactive publisher, archive scan and cron candidates. Integrity job unchanged.')
