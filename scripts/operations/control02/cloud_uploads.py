"""Validate large declarations on a disposable restore before changing 01 app config."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess

here = Path(__file__).resolve().parent
app = 'lab_library'
key = 'max_file_size'
# The deployed controller casts this setting to int and rejects all files at 0.
maximum = str(2**63 - 1)
set_args = ['config:app:set', app, key, '--value='+maximum]


def require(value, reason):
    if not value:
        raise RuntimeError(reason)


def configure(occ):
    def read():
        values = json.loads(occ('config:list', app, '--output=json'))['apps'][app]
        require(str(values['chunk_size']) == '5242880', 'Unexpected chunk size')
        return values.get(key)
    previous = read()
    if str(previous) == maximum:
        return
    require(previous is None or str(previous).isdecimal(), 'Unexpected size setting')
    print('Previous library maximum bytes', previous if previous is not None else 'default 10 GiB',flush=True)
    try:
        occ(*set_args)
        require(str(read()) == maximum, 'Library setting readback failed')
    except BaseException:
        if previous is None:
            occ('config:app:delete', app, key)
        else:
            occ('config:app:set', app, key, '--value='+str(previous))
        require(read() == previous, 'Cannot confirm previous library setting')
        raise


def live():
    require(os.geteuid()==0 and os.uname().nodename=='lab-control-01','01 root required')
    direct = runpy.run_path(str(here.parent/'nextcloud-library-direct.py'))
    cloud = direct['cloud']
    occ = cloud['occ']
    require(occ('app:getpath',app)==direct['target'] and
            app in direct['auto']['occ']('app:list')['enabled'], 'Unexpected library app')
    controller = 'lib/Controller/ApiController.php'
    digest = hashlib.sha256((direct['lib']/'app'/controller).read_bytes()).hexdigest()
    require(cloud['nc']('sha256sum',direct['target']+'/'+controller).split()[0]==digest,
            'Library controller changed')
    require(cloud['nc']('php','-r','echo PHP_INT_MAX;')==maximum,'Need 64-bit PHP')
    require(occ('config:app:get',app,'staging_root')==direct['queue'],'Unexpected staging')
    configure(occ)
    print('PASS 01 datasets and models use PHP integer maximum, 5 MiB chunks. No restart.')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--apply',action='store_true')
    mode.add_argument('--install-verified',action='store_true',help=argparse.SUPPRESS)
    if parser.parse_args().install_verified:
        live()
    else:
        require(os.getuid()==1000 and os.uname().nodename=='lab-control-01','Run as jay1an on 01')
        handoff=runpy.run_path(str(here/'cloud_handoff.py'))
        handoff['candidate_trial']()
        subprocess.run(['sudo','/usr/bin/python3','-IB',str(Path(__file__).resolve()),'--install-verified'],check=True)
