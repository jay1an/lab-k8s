#!/usr/bin/env python3
"""R34 operator entrypoints. Default is check/print; writes require --execute."""
import argparse, json, os, pathlib, stat, subprocess, sys
HERE = pathlib.Path(__file__).resolve().parent
ADMIN = "913005cc-de2e-4ecc-a987-8dd770bcaf98"
LEGACY = ["lab-coder-pilot-ws-datasets","lab-coder-pilot-ws-home","lab-coder-pilot-ws-models",
          "lab-coder-rollout-member-home","lab-datasets-585608cacffb4ccda426cec3c4d5dd6e",
          "lab-home-585608cacffb4ccda426cec3c4d5dd6e","lab-models-585608cacffb4ccda426cec3c4d5dd6e"]

def checkpoint(path):
    try: return json.loads(path.read_text())
    except (OSError, ValueError): return None

def copy(args):
    src, dst = pathlib.Path(args.source), pathlib.Path(args.target)
    cp = pathlib.Path(args.checkpoint)
    if not src.is_dir(): raise ValueError("source Home is missing")
    if not dst.is_dir(): raise ValueError("target volume path is missing")
    if cp.exists():
        doc = checkpoint(cp)
        if doc and doc.get("complete") and doc.get("target") == str(dst):
            return {"status": "ALREADY_COMPLETE", "checkpoint": str(cp)}
    if dst.exists() and any(dst.iterdir()) and not cp.exists():
        raise ValueError("target is non-empty without a checkpoint; refusing to overwrite")
    if not args.execute:
        return {"status": "DRY_RUN", "command": ["sudo", "rsync", "-aHAX", "--numeric-ids", "--partial",
                  str(src) + "/", str(dst) + "/"], "note": "run from the protected operator terminal; source remains"}
    if os.geteuid() != 0: raise ValueError("copy --execute requires root")
    dst.mkdir(parents=True, exist_ok=True)
    cp.parent.mkdir(parents=True, exist_ok=True)
    cp.write_text(json.dumps({"target": str(dst), "source": str(src), "complete": False}, indent=2)+"\n")
    r = subprocess.run(["rsync", "-aHAX", "--numeric-ids", "--partial", str(src)+"/", str(dst)+"/"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise ValueError("rsync failed; source retained; checkpoint left incomplete")
    cp.write_text(json.dumps({"target": str(dst), "source": str(src), "complete": True,
        "verified": False, "target_claim_uid": args.target_claim_uid,
        "target_volume": args.target_volume}, indent=2)+"\n")
    return {"status": "COPIED", "checkpoint": str(cp), "source_retained": True}


def verify(args):
    cp = pathlib.Path(args.checkpoint); doc = checkpoint(cp)
    if not doc or not doc.get("complete"): raise ValueError("copy checkpoint is incomplete")
    src, dst = pathlib.Path(args.source), pathlib.Path(args.target)
    if not src.is_dir() or not dst.is_dir(): raise ValueError("source/target path is missing")
    seen = {"files": 0, "links": 0, "bytes": 0, "samples": 0}
    for p in sorted(src.rglob("*")):
        q = dst / p.relative_to(src)
        if p.is_symlink():
            if not q.is_symlink() or os.readlink(p) != os.readlink(q):
                raise ValueError("symlink readback failed: " + str(p))
            seen["links"] += 1; continue
        if not q.exists(): raise ValueError("target path missing: " + str(p))
        a, b = p.lstat(), q.lstat()
        if stat.S_IFMT(a.st_mode) != stat.S_IFMT(b.st_mode): raise ValueError("type mismatch: " + str(p))
        if stat.S_IMODE(a.st_mode) != stat.S_IMODE(b.st_mode): raise ValueError("mode mismatch: " + str(p))
        if (a.st_uid, a.st_gid) != (b.st_uid, b.st_gid): raise ValueError("owner mismatch: " + str(p))
        if stat.S_ISREG(a.st_mode):
            seen["files"] += 1; seen["bytes"] += a.st_size
            if a.st_size <= 1024*1024:
                if p.read_bytes() != q.read_bytes(): raise ValueError("readback mismatch: " + str(p))
                seen["samples"] += 1
    doc.update({"verified": True, "verification": seen, "source": str(src), "target": str(dst),
                "target_claim_uid": doc.get("target_claim_uid"), "target_volume": doc.get("target_volume")})
    cp.write_text(json.dumps(doc, indent=2)+"\n")
    return {"status": "VERIFIED", "checkpoint": str(cp), "evidence": seen}

def switch(args):
    cp = pathlib.Path(args.checkpoint)
    doc = checkpoint(cp)
    if not doc or not doc.get("complete") or not doc.get("verified"):
        raise ValueError("copy/readback checkpoint is incomplete or unverified")
    if not pathlib.Path(args.target_path).is_dir(): raise ValueError("target volume is missing")
    if doc.get("target") != str(pathlib.Path(args.target_path)) or doc.get("target_claim_uid") != args.claim_uid or doc.get("target_volume") != args.volume:
        raise ValueError("checkpoint source/target claim/volume does not match this handoff")
    if not args.execute:
        return {"status": "DRY_RUN", "command": [args.w2_cli, "switch", "--owner", args.owner,
                  "--target", args.target], "env_required": "LAB_POLICY_DATABASE_URL private"}
    if os.geteuid() != 0: raise ValueError("switch --execute requires the protected operator terminal")
    status = subprocess.run([args.w2_cli, "status", "--owner", args.owner], capture_output=True, text=True)
    if status.returncode != 0: raise ValueError("W2 status failed")
    norm = subprocess.run([sys.executable, str(HERE/"w2_adapter.py"), "--owner", args.owner],
                          input=status.stdout, capture_output=True, text=True)
    if norm.returncode != 0: raise ValueError("W2 status rejected: "+norm.stderr.strip())
    state = json.loads(norm.stdout)
    if state["state"] != "COPYING": raise ValueError("W2 is not COPYING; switch refused")
    r = subprocess.run([args.w2_cli, "switch", "--owner", args.owner, "--target", args.target],
                       capture_output=True, text=True)
    if r.returncode != 0: raise ValueError("W2 switch failed")
    return {"status": "SWITCHED", "policy": r.stdout.strip(), "runtime_ready": "pending normal Runtime report"}

def abort(args):
    if not args.execute:
        return {"status": "DRY_RUN", "command": [args.w2_cli, "abort", "--owner", args.owner,
                  "--reason", args.reason], "then": "read-only kubectl verify old PVC binding before write"}
    if os.geteuid() != 0 and os.environ.get("R34_FIXTURE") != "1":
        raise ValueError("abort --execute requires the protected operator terminal")
    # Critical order: verify/restore the real old PVC binding BEFORE W2 abort
    # releases the gate. A bad binding must leave the migration COPYING.
    q = subprocess.run([args.kubectl, "get", "pvc", args.old_claim, "-n", args.namespace, "-o", "json"],
                       capture_output=True, text=True)
    if q.returncode != 0:
        raise ValueError("old PVC binding unverified; W2 abort not called; writes stay blocked")
    doc = json.loads(q.stdout); spec = doc.get("spec", {}); status = doc.get("status", {})
    if spec.get("volumeName") != args.old_pv or status.get("phase") != "Bound":
        raise ValueError("old PVC is not bound to the retained source; W2 abort not called; writes stay blocked")
    r = subprocess.run([args.w2_cli, "abort", "--owner", args.owner, "--reason", args.reason], capture_output=True, text=True)
    if r.returncode != 0: raise ValueError("W2 abort failed; old binding was verified but gate remains for retry")
    return {"status": "OLD_BINDING_VERIFIED_THEN_ABORTED", "policy": r.stdout.strip()}

def main():
    ap=argparse.ArgumentParser(); sub=ap.add_subparsers(dest="cmd", required=True)
    c=sub.add_parser("copy"); c.add_argument("--source",required=True); c.add_argument("--target",required=True); c.add_argument("--checkpoint",required=True); c.add_argument("--target-claim-uid",required=True); c.add_argument("--target-volume",required=True); c.add_argument("--execute",action="store_true")
    s=sub.add_parser("switch"); s.add_argument("--owner",default=ADMIN); s.add_argument("--w2-cli",required=True); s.add_argument("--target",required=True); s.add_argument("--target-path",required=True); s.add_argument("--checkpoint",required=True); s.add_argument("--claim-uid",required=True); s.add_argument("--volume",required=True); s.add_argument("--execute",action="store_true")
    a=sub.add_parser("abort"); a.add_argument("--owner",default=ADMIN); a.add_argument("--w2-cli",required=True); a.add_argument("--reason",required=True); a.add_argument("--kubectl",required=True); a.add_argument("--namespace",required=True); a.add_argument("--old-claim",required=True); a.add_argument("--old-pv",required=True); a.add_argument("--execute",action="store_true")
    v=sub.add_parser("verify"); v.add_argument("--source",required=True); v.add_argument("--target",required=True); v.add_argument("--checkpoint",required=True)
    r=sub.add_parser("retire-plan"); r.add_argument("--members",action="store_true")
    args=ap.parse_args()
    try:
        if args.cmd=="copy": out=copy(args)
        elif args.cmd=="verify": out=verify(args)
        elif args.cmd=="switch": out=switch(args)
        elif args.cmd=="abort": out=abort(args)
        else: out={"status":"CHECK_ONLY","legacy_whitelist":LEGACY,"member_scopes":["coder-u-ef9e04e7-5ecd-4248-8d0f-00eaf4a11286","u-585608cacffb4ccda426cec3c4d5dd6e"],"destructive":False}
    except Exception as exc:
        print("REFUSED: "+str(exc),file=sys.stderr); return 2
    print(json.dumps(out)); return 0
if __name__=="__main__": sys.exit(main())
