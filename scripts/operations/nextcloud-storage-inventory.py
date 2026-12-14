"""Operator inventory only. Never enumerate documents or display paths to user files."""
import json
from pathlib import Path
import re
import runpy
import subprocess

pilot = runpy.run_path(str(Path(__file__).with_name('nextcloud-pilot.py')))
read = pilot['read']


def role(label):
    for kind,pattern in [('submission','staging|incoming|upload|submit|submission|提交|暂存|待归档|上传'),
                         ('archive','archive|归档|论文|thesis'),('datasets','datasets'),('models','models')]:
        if re.search(pattern,str(label),re.I):
            return kind
    return 'other'


def sudo(*args):
    return subprocess.check_output(['sudo','-n',*args],text=True,timeout=30,
                                   stderr=subprocess.DEVNULL).strip()


def main():
    # Read only container mount metadata and Compose service names.
    names=sudo('docker','ps','--filter','label=com.docker.compose.project=research-archive',
               '--format','{{.Names}}').splitlines()
    pilot['check']('ra-app' in names,'Unexpected Compose project')
    for name in names:
        mounts=json.loads(sudo('docker','inspect','--format','{{json .Mounts}}',name))
        if not any(m['Destination']=='/var/www/html' for m in mounts):
            continue
        print('Nextcloud container',name)
        for m in mounts:
            target=m['Destination']
            if target in ('/var/www/html','/archive-ro','/archive-store','/datasets','/models'):
                source=m['Source']
                print('mount',target,m['Type'],'rw',m['RW'],'on /mnt/nas',source.startswith('/mnt/nas/'),
                      'NAS root',source.rstrip('/')=='/mnt/nas')
    for kind in ('datasets','models'):
        p=Path('/mnt/nas')/kind
        source=subprocess.check_output(['findmnt','-n','-T',p,'-o','SOURCE'],text=True).strip()
        print(kind,'expected NAS',source=='192.168.1.201:/nas' and not p.is_symlink() and p.is_dir(),
              'UID 99 owner',p.stat().st_uid==99,'mode',oct(p.stat().st_mode & 0o777))
    provider=read('user_oidc:provider','nextcloud')
    group_ids={pilot['mapped'](provider['id'],'/lab-'+x) for x in ('students','teachers')}
    groups={}
    def alias(group):
        return groups.setdefault(group,'G'+str(len(groups)+1))
    for mount in read('files_external:list'):
        print('external',mount['mount_id'],'category',role(mount['mount_point']),
              'read only',bool(mount['options'].get('readonly')) if isinstance(mount['options'],dict) else 'unknown',
              'groups',[alias(g) for g in mount['applicable_groups']],
              'explicit users',len(mount['applicable_users']))
    listing=read('groupfolders:list')
    folders=listing.values() if isinstance(listing,dict) else listing
    for folder in folders:
        rules=folder.get('groups',{})
        print('group folder',role(folder.get('mount_point',folder.get('mountPoint',''))),
              'group permissions',[(alias(g),v if type(v) is int else 'configured') for g,v in rules.items()],
              'advanced ACL',bool(folder.get('acl',False)))
    print('Existing group rules directly name a Keycloak student/teacher group',bool(group_ids&groups.keys()))
    for uid in read('user:list','--limit=1000'):
        pilot['check'](uid and not uid.startswith('-'),'Unexpected user key')
        info=read('user:info',uid)
        if info['backend']=='Database':
            print('local enabled',info['enabled'],'admin','admin' in info['groups'],
                  'matched archive groups',[groups[g] for g in info['groups'] if g in groups])
        else:
            print('federated','enabled',info['enabled'],'admin','admin' in info['groups'],
                  'legacy groups',len(set(info['groups'])&groups.keys()))
    for job in ('watch','backup','verify','security'):
        unit='research-archive-'+job
        state=subprocess.run(['systemctl','is-active',unit+'.timer'],capture_output=True,text=True)
        last=subprocess.check_output(['systemctl','show',unit+'.service','-p','Result','--value'],text=True)
        print(job,state.stdout.strip(),last.strip())
    print('Inventory only. No data or settings changed.')


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit('Inventory incomplete: '+type(exc).__name__) from None
