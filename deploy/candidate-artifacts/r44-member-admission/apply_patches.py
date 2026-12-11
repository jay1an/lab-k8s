#!/usr/bin/env python3
"""Apply/resume/rollback per-object JSON Patches with UID and field guards."""
import argparse, json, subprocess, sys

def value_at(obj, pointer):
    cur = obj
    for part in pointer.lstrip("/").split("/") if pointer else []:
        part = part.replace("~1", "/").replace("~0", "~")
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    return cur

def plan(obj, entry):
    if obj.get("metadata", {}).get("uid") != entry["uid"]:
        return "conflict-uid"
    guards = {op["path"]: op["value"] for op in entry["patch"] if op["op"] == "test"}
    targets = {op["path"]: op["value"] for op in entry["patch"] if op["op"] == "replace"}
    if not targets or set(guards) != set(targets) | {"/metadata/uid"}:
        return "conflict-field"
    if guards["/metadata/uid"] != entry["uid"]:
        return "conflict-uid"
    try:
        observed = {path: value_at(obj, path) for path in targets}
    except (KeyError, IndexError, TypeError):
        return "conflict-field"
    if observed == targets:
        return "skip"
    if all(value == guards[path] for path, value in observed.items()):
        return "apply"
    return "conflict-field"

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file", required=True); ap.add_argument("--direction", choices=["apply", "rollback"], default="apply")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="send JSON Patch with --dry-run=server")
    mode.add_argument("--sync", action="store_true", help="persist JSON Patch")
    a = ap.parse_args()
    with open(a.file, encoding="utf-8") as handle:
        doc = json.load(handle)
    entries = doc["patches"] if a.direction == "apply" else doc["rollback"]
    for e in entries:
        got = subprocess.run(["kubectl", "get", e["kind"], e["name"]] + (["-n", e["namespace"]] if e.get("namespace") else []) + ["-o", "json"],
                             capture_output=True, text=True, timeout=15)
        if got.returncode != 0:
            print(f"{e['kind']}/{e['name']}: read failed: {got.stderr.strip()}", file=sys.stderr); return 1
        obj = json.loads(got.stdout); state = plan(obj, e)
        print(f"{e['kind']}/{e['name']}: {state}")
        if state in ("conflict-uid", "conflict-field"):
            print("refusing to continue on a changed object", file=sys.stderr); return 1
        if state == "skip" or (not a.dry_run and not a.sync): continue
        payload = json.dumps(e["patch"])
        cmd = ["kubectl", "patch", e["kind"], e["name"]] + (["-n", e["namespace"]] if e.get("namespace") else []) + ["--type=json", "-p", payload]
        if a.dry_run: cmd += ["--dry-run=server"]
        subprocess.run(cmd, check=True)
    return 0

if __name__ == "__main__":
    sys.exit(main())
