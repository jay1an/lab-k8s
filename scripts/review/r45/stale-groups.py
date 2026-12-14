"""Run a worker helper with a fake php command. No Nextcloud instance is used."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

helper = Path(sys.argv[1]).resolve()
with TemporaryDirectory() as folder:
    tmp = Path(folder)
    php = tmp / "php"
    php.write_text("""#!/usr/bin/env python3
import json, sys
from pathlib import Path
store = Path("memberships")
groups = json.loads(store.read_text())
if sys.argv[2] == "user:info":
    print(json.dumps({"groups": groups}))
elif sys.argv[2] == "group:removeuser":
    groups.remove(sys.argv[3])
    store.write_text(json.dumps(groups))
else:
    sys.exit(2)
""")
    php.chmod(0o700)
    store = tmp / "memberships"
    store.write_text(json.dumps(["student", "teacher", "unrelated-project"]))
    env = dict(PATH=f"{tmp}:/usr/bin:/bin", TMPDIR=folder, NC=folder, UID_TO_FIX="fixture",
               KEEP_GIDS="teacher", MANAGED_GIDS="student,teacher")
    subprocess.run(["sh", helper], env=env, cwd=tmp, check=True)
    if sorted(json.loads(store.read_text())) != ["teacher", "unrelated-project"]:
        sys.exit("expected removal of the stale student membership only")
    expected = store.read_bytes()
    subprocess.run(["sh", helper], env=env, cwd=tmp, check=True)
    assert store.read_bytes() == expected
    for case in ({"UID_TO_FIX": "admin"}, {"MANAGED_GIDS": ""}, {"KEEP_GIDS": "outside"}):
        result = subprocess.run(["sh", helper], env={**env, **case}, cwd=tmp, capture_output=True)
        if result.returncode == 0 or store.read_bytes() != expected:
            sys.exit("unsafe group scope accepted")
    print("repeat, admin refusal, empty scope and invalid keep set PASS")
