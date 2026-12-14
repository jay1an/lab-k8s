"""Read-only summary for the operator. Do not output identities, paths or secrets."""
import json
from pathlib import Path
import runpy

pilot = runpy.run_path(str(Path(__file__).with_name('nextcloud-pilot.py')))


def audit(read, subject):
    provider = read('user_oidc:provider', 'nextcloud')
    uid = pilot['mapped'](provider['id'], subject)
    gid = pilot['mapped'](provider['id'], pilot['GROUP'])
    accounts = read('user:list', '--limit=1000')
    pilot['check'](uid in accounts and len(accounts)<1000, 'Check pilot and account inventory')
    mounts = read('files_external:list')
    pilot['mount_check'](mounts, uid, gid)
    admins = 0
    for index, name in enumerate(sorted(accounts), 1):
        pilot['check'](not name.startswith('-'), 'Check account identifier')
        info = read('user:info',name)
        groups = set(info['groups'])
        local = info['backend'] == 'Database'
        admin = 'admin' in groups
        admins += int(local and admin and info['enabled'])
        hits = sum(name in m['applicable_users'] or bool(groups.intersection(m['applicable_groups']))
                   for m in mounts)
        print('account',index,'pilot' if name == uid else 'local' if local else 'other',
              'enabled',info['enabled'],'admin',admin,'groups',len(groups),
              'external mounts matched',hits)
    print('Enabled local administrators',admins)
    if 'groupfolders' in read('app:list')['enabled']:
        folders = read('groupfolders:list')
        print('Shared folders',len(folders))
        for index, entry in enumerate(folders.values() if isinstance(folders,dict) else folders,1):
            rules = entry.get('groups') if isinstance(entry,dict) else None
            print('folder',index,'group rules',len(rules) if isinstance(rules,(dict,list)) else 'unknown',
                  'student group named',gid in rules if isinstance(rules,dict) else 'unknown')
    print('Inventory only. No changes made.')


if __name__=='__main__':
    try:
        subject=json.loads(pilot['ACCOUNT'].read_text())['idp_user_id']
        audit(pilot['read'],subject)
    except Exception as exc:
        raise SystemExit(str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__) from None
