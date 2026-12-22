#!/usr/bin/env python3
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import helpers
if __name__ == '__main__':
    node = None
    if '--node' in sys.argv:
        i = sys.argv.index('--node')
        if i + 1 >= len(sys.argv): raise SystemExit('--node requires a value')
        node = sys.argv[i + 1]
    sys.exit(helpers.main('prepare', node))
