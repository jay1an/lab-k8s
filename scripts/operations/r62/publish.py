"""Stage the portal transition notifications with the previous frontend preserved."""
from pathlib import Path
import sys

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'r59'))
import portal

revision = '4176f15e23100f33aebfae6ee1063b826a0e8786'
dist = portal.root/'target/r62'/('portal-'+revision)/'web/lab-portal/dist'
digest = '36c505ef8b71c39ebb4aaa66711d91f8053a93548c4cd7e07a999b4049ee9dc8'
prior = 'portal-r59-f15f42c78dca'


if __name__=='__main__':
    portal.require(len(sys.argv)==2 and sys.argv[1] in ('--check','--verify','--release'),'mode')
    portal.require(portal.services.k('config','current-context')=='kubernetes-admin@lab-gpu-cloud','context')
    if sys.argv[1]!='--verify':
        portal.verify('--preview',dist)
    portal.publish(dist,revision,digest,'r62',prior,portal.verify,sys.argv[1])
