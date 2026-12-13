"""Check the R45 conflict CLI on synthetic Nextcloud 34 user:list exports."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

user = {"user_id": "local", "display_name": "Local", "email": "a@example.invalid", "backend": "Database"}
detail = {"local": user}
failed = []
with TemporaryDirectory() as tmp:
    nc, kc = Path(tmp) / "nc.json", Path(tmp) / "kc.json"
    for title, data, name, email, expected in [
        ("clean", detail, "student", "b@example.invalid", 0),
        ("name", detail, "LOCAL", "b@example.invalid", 1),
        ("email", detail, "student", "A@example.invalid", 1),
        ("null-email", detail, "student", None, 2),
        ("null-name", detail, None, "b@example.invalid", 2),
        ("blank-email", detail, "student", "  ", 2),
        ("uid-redaction", {"example-uid": "Local"}, "student", "a@example.invalid", 2),
        ("missing-info", {"local": "Local"}, "student", "a@example.invalid", None),
        ("empty-display", {"local": ""}, "student", "a@example.invalid", None),
    ]:
        nc.write_text(json.dumps(data))
        kc.write_text(json.dumps([{"username": name, "email": email}]))
        result = subprocess.run([sys.executable, sys.argv[1], nc, kc], capture_output=True, timeout=10)
        ok = result.returncode == expected if expected is not None else result.returncode != 0
        ok = ok and b"Traceback" not in result.stderr
        if b"example-uid" in (result.stdout + result.stderr).lower():
            print(title, "unredacted UID")
            ok = False
        if expected == 1 and b"a@example.invalid" in (result.stdout + result.stderr).lower():
            print(title, "unredacted email")
            ok = False
        print(title, result.returncode, "PASS" if ok else "FAIL")
        if not ok:
            failed.append(title)
sys.exit(int(bool(failed)))
