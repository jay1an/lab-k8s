"""Install the three-database schedule for the existing control-node operator."""
import os
from pathlib import Path
import runpy
import subprocess

root=Path(__file__).resolve().parent
b=runpy.run_path(str(root/'backup.py'))
home=b['PG_HOME']
worker=home/'backup.py'
marker='# lab-platform-backup-v1'
prefix=f'cd {home} && /usr/bin/python3 -IB {worker} pg'
# Host uses UTC. 02:17, 08:17, 14:17 and 20:17 Singapore time.
jobs=[f'17 */6 * * * {prefix} backup >> {home}/backup.log 2>&1 {marker}',
      f'47 18 * * 6 {prefix} verify >> {home}/verify.log 2>&1 {marker}']


def cron():
    result=subprocess.run(['/usr/bin/crontab','-l'],capture_output=True,text=True,env=dict(os.environ,LC_ALL='C'))
    if result.returncode and 'no crontab for' not in result.stderr:
        raise RuntimeError('Cannot read crontab')
    return result.stdout


if __name__=='__main__':
    os.umask(0o077)
    b['require'](os.getuid()==1000 and os.uname().nodename=='lab-control-01','control node only')
    b['directory'](home)
    b['atomic'](worker,(root/'backup.py').read_bytes(),True)
    action='verify' if (home/'last-restore').is_file() else 'init'
    subprocess.run(['/usr/bin/python3','-IB',worker,'pg',action],check=True,cwd=home,
                   env={'HOME':'/home/jay1an','PATH':'/usr/bin:/bin','LANG':'C.UTF-8'})
    original=cron()
    lines=[s for s in original.splitlines() if not s.endswith(marker)]
    updated='\n'.join(lines+jobs)+'\n'
    if original!=updated:
        if not (home/'crontab.before').exists():
            b['atomic'](home/'crontab.before',original.encode())
        b['require'](cron()==original,'crontab changed during install')
        subprocess.run(['/usr/bin/crontab','-'],input=updated,text=True,check=True)
    b['require'](cron()==updated,'crontab verification failed')
    print('PASS installed PG 6-hour backup and weekly isolated verification')
