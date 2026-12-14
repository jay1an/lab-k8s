"""Publish only the two already read-only binds as scoped Nextcloud mounts."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys

here = Path(__file__).resolve().parent
binding = runpy.run_path(str(here/'nextcloud-library-bind.py'))
lib = runpy.run_path(str(here.parents[1]/'deploy/platform/nextcloud/library/provision.py'))
student = hashlib.sha256(b'1_0_/lab-students').hexdigest()
teacher = hashlib.sha256(b'1_0_/lab-teachers').hexdigest()
admins = 'lab-library-admins'
names = lib['LIBRARIES']
state_path = Path('/var/lib/lab-library/cloud-read-v1.json')


class Stop(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Stop(message)


class ReadOnly(lib['Provision']):
    def members(self):
        # No personal directories or files:scan on the read-only stage.
        return []

    def plan(self, *args):
        result = super().plan(*args)
        require(not result['users'] and not result['upload_dirs'] and
                all(m['action'] == 'create' for m in result['mounts']), 'Existing mount, refusing changes')
        return result

    def verify(self, with_admin):
        rows = self.mounts()
        owned = json.loads(self.state_path.read_text())['created_mounts']
        require(len(owned) == 2 and {m['library'] for m in owned} == set(names), 'Unexpected state')
        for item in owned:
            name = item['library']
            matches = [m for m in rows if m['mount_point'].strip('/').casefold() == name]
            require(len(matches) == 1, 'Missing or duplicate mount')
            m = matches[0]
            opts = m.get('options') or {}
            require(m['mount_id'] == item['mount_id'] and
                    m['configuration']['datadir'] == self.sources[name] == item['source'] and
                    not m['applicable_users'] and
                    set(m['applicable_groups']) == ({self.group, admins} if with_admin else {self.group})
                    and opts.get('readonly') is True and opts.get('enable_sharing') is False
                    and str(opts.get('filesystem_check_changes')) == '1',
                    'Mount ID, source, scope or options mismatch')
        return owned

    def remove(self):
        record = json.loads(self.state_path.read_text())
        require(not record['created_dirs'] and not record['changed_options']
                and record['original']['sources'] == self.sources and record['original']['group'] == self.group,
                'Unrecognized rollback file')
        self.rollback(self.state_path)
        self.state_path.unlink()
        print('Removed only recorded library mounts. Files retained.', flush=True)

    def publish(self):
        if self.state_path.exists():
            self.verify(True)
            print('Already configured. No changes.')
            return
        original = self.mounts()
        require(all(m['mount_point'].strip('/').casefold() not in names for m in original),
                'Unmanaged mount at target path')
        try:
            self.apply()
            for item in self.verify(False):
                lib['checked'](self.occ+['files_external:applicable','--add-group',admins,str(item['mount_id'])],
                               'add library administrator group')
            self.verify(True)
            remaining = [m for m in self.mounts() if m['mount_point'].strip('/') not in names]
            require(remaining == original, 'Previous external mounts changed')
        except BaseException:
            if self.state_path.exists():
                print('Checking rollback of newly created mounts.',flush=True)
                self.remove()
            raise
        print('PASS: datasets and models read-only, sharing disabled. No uploads enabled.')


def main(mode):
    require(os.geteuid() == 0, 'Run as control-node operator with sudo')
    os.umask(0o077)
    occ = ['/usr/bin/docker','exec','-u','99','ra-app','php','/var/www/html/occ']
    host = {name:'/mnt/nas/'+name for name in names}
    runner = ReadOnly(dict(data_root='/unused', nas_mount='/mnt/nas', sources=host, occ=occ,
                           submit_members_command=occ+['group:list','--output=json'],
                           submit_group=student, state_file=str(state_path)))
    # OCC runs in ra-app, whose bind destinations differ from host paths.
    runner.sources = {name:'/'+name for name in names}
    if mode == 'rollback':
        require(state_path.is_file(), 'No recorded mounts')
        runner.remove()
        return
    require(binding['identity'](), 'Unexpected app identity')
    live = binding['mounts']()
    require(all(live.get('/'+n) == ('bind',host[n],False) for n in names), 'Read-only binds required')
    binding['check_dirs']()
    groups = runner.groups()
    require(len(groups.get(student, [])) == 3 and len(groups.get(teacher, [])) == 2 and
            len(groups.get(admins, [])) == 1 and set(groups[admins]) <= set(groups[teacher]) & set(groups['admin'])
            and set(groups[student]).isdisjoint(groups[teacher]), 'Unexpected role assignments')
    for uid in groups[student]+groups[teacher]:
        info = runner.occ_json(['user:info',uid,'--output=json'])
        expected = {student} if uid in groups[student] else {teacher}
        if uid in groups[admins]:
            expected.update({admins,'admin'})
        require(info['enabled'] and info['backend']=='user_oidc' and set(info['groups']) == expected,
                'Unexpected account or legacy membership')
    legacy = [m for m in runner.mounts() if m['mount_point'].strip('/').casefold() not in names]
    require(len(legacy)==1 and legacy[0]['mount_id']==1 and not legacy[0]['applicable_users'] and
            len(legacy[0]['applicable_groups'])==2 and
            not set(legacy[0]['applicable_groups']) & {student,teacher,admins,'admin'}, 'Legacy scope changed')
    if mode == 'apply':
        runner.publish()
    elif state_path.exists():
        runner.verify(True)
        print('Read-only scopes verified')
    else:
        runner.plan()
        print('Preview: datasets and models for students and library admins only. No changes.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--apply',action='store_const',const='apply',dest='mode')
    modes.add_argument('--rollback',action='store_const',const='rollback',dest='mode')
    args = parser.parse_args()
    try:
        with open('/run/lock/lab-candidate-a1.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            main(args.mode)
    except Stop as e:
        raise SystemExit(str(e)) from None
    except Exception as e:
        frames = []
        tb = e.__traceback__
        while tb:
            frames.append(Path(tb.tb_frame.f_code.co_filename).name+'@'+str(tb.tb_lineno))
            tb=tb.tb_next
        raise SystemExit('Stopped '+type(e).__name__+' '+','.join(frames)) from None
