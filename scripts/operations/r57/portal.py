"""Publish the R57 portal to the current approved API. The real browser is checked before and after."""
from pathlib import Path
import subprocess
import sys
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import pin
from portal_assets import publish,require
from pin import tpl,revision

dist=tpl.folder/('portal-'+revision)/'web/lab-portal/dist'
digest='12fd2782dd6d7b253bfc7d45e982d5f883ce525516d3b9108a5c5e6318e7e057'


def browser(*args):
    subprocess.run([sys.executable,'-IBu',tpl.root/'scripts/review/r57/browser.py',*args],timeout=145,check=True)


def verify():
    pin.verify()
    browser()


if __name__=='__main__':
    require(len(sys.argv)==2 and sys.argv[1] in ('--check','--verify','--release'),'mode')
    if sys.argv[1]!='--verify':
        pin.verify()
        browser('--preview',dist)
    publish(dist,revision,digest,'r57','portal-r55-378054f3f298',verify,sys.argv[1])
