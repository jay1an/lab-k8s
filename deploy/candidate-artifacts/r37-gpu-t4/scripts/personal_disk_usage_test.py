#!/usr/bin/env python3
"""Run the real agent metadata script with trusted substitutions as non-root."""
import json
import os
import pathlib
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "personal_disk_usage.sh"

def main():
    if os.geteuid() == 0:
        raise SystemExit("this test must run as an ordinary non-root user")
    raw = SCRIPT.read_text()
    for placeholder in ("${owner_id}", "${workspace_id}", "${volume_name}", "${home_path}"):
        assert placeholder in raw, placeholder
    owner = "0a985f29-705f-46bb-bf6d-caf0e8915d62"
    workspace = "3aaf7f16-e95f-4e45-a454-40a120aa249f"
    volume = "pvc-c982d44d-3c1f-4f5c-86bf-b2be0574947e"
    with tempfile.TemporaryDirectory() as home:
        rendered = (raw.replace("${owner_id}", owner)
                       .replace("${workspace_id}", workspace)
                       .replace("${volume_name}", volume)
                       .replace("${home_path}", home))
        out = subprocess.run(["sh", "-c", rendered], check=True, text=True, capture_output=True).stdout
        st = os.statvfs(home)
        frsize = st.f_frsize or st.f_bsize
        expected_total = st.f_blocks * frsize
        expected_used = (st.f_blocks - st.f_bfree) * frsize
        expected_available = st.f_bavail * frsize
    lines = [line for line in out.splitlines() if line.strip()]
    assert len(lines) == 1, out
    doc = json.loads(lines[0])
    assert doc["schema_version"] == 1
    assert doc["owner_id"] == owner and doc["workspace_id"] == workspace
    assert doc["volume_name"] == volume
    assert doc["total_bytes"] == expected_total
    assert doc["used_bytes"] == expected_used
    assert doc["available_bytes"] == expected_available
    assert doc["used_bytes"] >= 0 and doc["available_bytes"] >= 0
    assert "du " not in raw and "os.walk" not in raw and "open(" not in raw
    print("personal_disk_usage_v1 script OK: one-line JSON, trusted bindings, non-root statvfs")

if __name__ == "__main__":
    main()
