#!/usr/bin/env python3
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import helpers
if __name__ == '__main__': sys.exit(helpers.main('probe'))
