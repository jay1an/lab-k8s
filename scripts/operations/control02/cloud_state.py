"""Create or validate only empty local Nextcloud state directories on 02."""
import os
from pathlib import Path
import shutil
import stat

base=Path('/var/lib/lab-platform-02/cloud-state')
roles={'app':(99,'10Gi'),'db':(70,'20Gi')}


def check(ok,reason):
    if not ok:
        raise RuntimeError(reason)


def prepare(root):
    parent=root.parent
    check(parent.resolve(strict=True)==parent and parent.is_dir() and parent.stat().st_uid==0 and
          not parent.stat().st_mode & 0o022,'unsafe parent')
    check(parent.stat().st_dev==Path('/').stat().st_dev and shutil.disk_usage(parent).free>40*1024**3,
          'unexpected system disk or insufficient free space')
    root.mkdir(mode=0o700,exist_ok=True)
    for directory,owner in [(root,0)]+[(root/role,uid) for role,(uid,_) in roles.items()]:
        if directory != root and not os.path.lexists(directory):
            directory.mkdir(mode=0o700)
            os.chown(directory,owner,owner)
        info=directory.lstat()
        check(stat.S_ISDIR(info.st_mode) and info.st_dev==parent.stat().st_dev and
              not directory.is_mount() and stat.S_IMODE(info.st_mode)==0o700 and
              info.st_uid==info.st_gid==owner,'unexpected volume metadata')
        if directory != root:
            check(not any(directory.iterdir()),'refusing to reuse a nonempty state directory')
    print('PASS 02 empty local state directories, owners 99 and 70')


if __name__=='__main__':
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-02' and
          Path('/etc/machine-id').read_text().strip()=='06ad7c7d67d14b999bf0a196f0142435',
          'unexpected target')
    os.umask(0o077)
    prepare(base)
