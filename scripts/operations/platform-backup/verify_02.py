"""Restore the NAS copy into a disposable, memory-only PG pod pinned to node 02."""
import argparse
from pathlib import Path
import runpy

base=Path(__file__).resolve().parent
b=runpy.run_path(str(base/'backup.py'))


def verify(pull=False):
    runpy.run_path(str(base/'check.py'))['check']()
    home=b['PG_HOME']
    name=(home/'last-backup').read_text().strip()
    path=max((b['BASE']/'lab-pg-v1').glob('*.aes'))
    b['require'](path.name==name,'backup rotation; retry')
    payload=b['decrypt'](b['read'](home/'key',32),path)
    b['pg_restore'](payload,'lab-control-02',pull=pull)
    print('PASS 02 isolated restore and teardown',name)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-pull',action='store_true')
    verify(parser.parse_args().allow_pull)
