"""Publish the portal assets, with account, catalog and GPU read checks before and after."""
from pathlib import Path
import subprocess
import sys
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import services
from portal_assets import publish,require

revision='2a25c73ee088e594183483ab8e033d42b7f24c29'
dist=services.build.target/('portal-'+revision)/'web/lab-portal/dist'
digest='4e40caddae07f5c2316cc7e8ad9322281c400e4d2cfd4dd7f39da985d9bcaa2e'


def verify(*args):
    services.health(True)
    services.pin.verify()
    for suite in ('r57/browser.py','r58/portal.py'):
        subprocess.run([sys.executable,'-IBu',services.build.root/'scripts/review'/suite,*args],timeout=180,check=True)


if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1] in ('--check','--verify','--release'),'mode')
    require(services.k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    if sys.argv[1]!='--verify':
        verify('--preview',dist)
    publish(dist,revision,digest,'r58','portal-r57-f9e679ec175a',verify,sys.argv[1])
