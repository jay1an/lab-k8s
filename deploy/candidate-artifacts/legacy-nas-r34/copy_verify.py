#!/usr/bin/env python3
"""Small isolated copy/readback fixture; not a production Home copy."""
import argparse, hashlib, json, os, pathlib, shutil, stat, sys

def digest(path):
    h = hashlib.sha256()
    for part in sorted(path.rglob("*")):
        h.update(str(part.relative_to(path)).encode())
        if part.is_symlink(): h.update(os.readlink(part).encode())
        elif part.is_file(): h.update(part.read_bytes())
    return h.hexdigest()

def copy(source, target):
    source, target = pathlib.Path(source), pathlib.Path(target)
    if target.exists(): raise ValueError("target exists; refusing overwrite")
    shutil.copytree(source, target, symlinks=True, copy_function=shutil.copy2)
    if digest(source) != digest(target): raise ValueError("copy readback digest mismatch")
    for p in source.rglob("*"):
        q = target / p.relative_to(source)
        if p.is_symlink() and os.readlink(p) != os.readlink(q): raise ValueError("symlink mismatch")
        if not p.is_symlink() and stat.S_IMODE(p.stat().st_mode) != stat.S_IMODE(q.stat().st_mode):
            raise ValueError("mode mismatch: " + str(p))
    return {"files": len([p for p in source.rglob("*") if p.is_file() or p.is_symlink()]), "digest": digest(target)}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--source", required=True); ap.add_argument("--target", required=True); a = ap.parse_args()
    try:
        print(json.dumps(copy(a.source, a.target))); return 0
    except Exception as exc:
        print("REFUSED: " + str(exc), file=sys.stderr); return 2
if __name__ == "__main__": sys.exit(main())
