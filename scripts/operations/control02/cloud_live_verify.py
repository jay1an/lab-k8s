"""Recover a completed daily Nextcloud snapshot to disposable RAM. Run on 01."""
import argparse
import json
import os
from pathlib import Path
import re
import resource
import runpy
import shutil
import tempfile

here=Path(__file__).resolve().parent
u=runpy.run_path(str(here/'cloud_cutover.py'))
daily,t,check=u['daily'],u['t'],u['check']
b=daily['b']


def verify(stamp, candidate=None):
    check(os.geteuid()==0 and os.uname().nodename=='lab-control-01','run via sudo on 01')
    os.environ['KUBECONFIG']='/etc/kubernetes/admin.conf'
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    check(re.fullmatch(r'\d{8}T\d{12}',stamp),'invalid batch')
    b['check_nas']()
    folder=daily['dest']/stamp
    check(folder.resolve(strict=True)==folder,'bad backup path')
    key=daily['derive'](stamp)
    meta=json.loads(b['decrypt'](key,folder/'manifest.aes'))
    check(meta['stamp']==stamp and meta['frozen'] is False,'daily batch required')
    check(meta['app'][0]<512*1024**2 and meta['files'][0]<900*1024**2,'large batch needs more RAM')
    check(b['run'](['findmnt','-n','-T','/dev/shm','-o','FSTYPE']).strip()==b'tmpfs'
          and shutil.disk_usage('/dev/shm').free>6*1024**3 and
          not Path('/proc/swaps').read_text().splitlines()[1:],'RAM unavailable')
    with tempfile.TemporaryDirectory(dir='/dev/shm') as d:
        tmp=Path(d)
        (tmp/'db').write_bytes(b['decrypt'](key,folder/'db.aes'))
        for label in ('app','files'):
            with (tmp/label).open('xb') as out:
                daily['cloud']['recover'](folder,key,label,meta[label],out)
        t['web']['unpack'](tmp/'app',tmp,{'_data'},flat_app=True)
        store=tmp/'store'
        store.mkdir()
        n=t['web']['unpack'](tmp/'files',store,set(daily['roots']))
        check(n>0 and all((store/r).is_dir() for r in daily['roots']),'missing NAS roots')
        print('PASS authenticated NAS restore, regular files',n,flush=True)
        config=tmp/'_data/config/zzzzzz-lab-runtime.config.php'
        check(not config.is_symlink() and config.read_text()==u['r']['config'],'unexpected runtime config')
        def before(name):
            maximum=t['execute'](name,'app',['php','/var/www/html/occ','config:app:get','lab_library','max_file_size'])
            check(maximum.strip()==b'9223372036854775807','library setting lost')
        options = {"prepare":u["h"]["prepare_trial"], "counts":meta["counts"], "transfer":u["transfer"],
                   "before_start":before, "upload":u["h"]["upload"]}
        if candidate is not None:
            candidate(tmp, options)
        t["trial"](tmp, options)
    print('PASS daily snapshot',stamp,'isolated restore and cleanup')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('stamp')
    verify(parser.parse_args().stamp)
