"""Build only the historical R58 versions. Use release_plan.py for current builds."""

import argparse
import os
import sys
from pathlib import Path

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from releases import build as compiler

revision = '6a2c9627daba7b016d342e617eeed189bb5bbfd9'
revisions = {
    'lab-policy': '676d1b8088abf19a5438fb84c6ffc83e16c9d6de',
    'lab-runtime': '46a4b09ac918de8c4b16263f7d257094b016e016',
}


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    os.umask(0o077)
    for service in compiler.services:
        compiler.build(service, revisions.get(service, revision))
