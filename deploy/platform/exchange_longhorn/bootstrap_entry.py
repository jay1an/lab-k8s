#!/usr/bin/env python3
"""Image entrypoint for the non-root bootstrap container.

The image runs this file with exactly eight argv values:
UID GID storage_id claim coder_uuid pvc_uid volume_handle generation.
The same `bootstrap.initialize` implementation is used by offline tests.
"""
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bootstrap

def main():
    if len(sys.argv) != 9:
        print(json.dumps({"verified": False, "error": "eight bootstrap arguments required"})); return 2
    try:
        uid = int(sys.argv[1]); gid = int(sys.argv[2])
        root = os.environ.get("LAB_EXCHANGE_BOOTSTRAP_ROOT", "/bootstrap") if os.environ.get("LAB_EXCHANGE_BOOTSTRAP_OFFLINE") == "1" else "/bootstrap"
        evidence = bootstrap.initialize(root, uid, gid, sys.argv[3], sys.argv[5], sys.argv[6], sys.argv[7],
                                         int(sys.argv[8]), enforce_process=True)
        print(json.dumps(evidence, ensure_ascii=False, sort_keys=True)); return 0
    except Exception as exc:
        print(json.dumps({"verified": False, "error": str(exc)[:300]}, ensure_ascii=False)); return 1
if __name__ == "__main__": sys.exit(main())
