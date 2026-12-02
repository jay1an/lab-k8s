#!/usr/bin/env python3
"""R34 operator entrypoints. Default is check/print; writes require --execute."""
import argparse, json, os, pathlib, subprocess, sys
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
    cp.write_text(json.dumps({"target": str(dst), "source": str(src), "complete": True}, indent=2)+"\n")
    return {"status": "COPIED", "checkpoint": str(cp), "source_retained": True}

def switch(args):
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
    if os.geteuid() != 0: raise ValueError("abort --execute requires the protected operator terminal")
    r = subprocess.run([args.w2_cli, "abort", "--owner", args.owner, "--reason", args.reason], capture_output=True, text=True)
    if r.returncode != 0: raise ValueError("W2 abort failed")
    # Do not declare recovery from the DB alone; require a fresh binding read.
    q = subprocess.run([args.kubectl, "get", "pvc", args.old_claim, "-n", args.namespace, "-o", "json"],
                       capture_output=True, text=True)
    if q.returncode != 0: raise ValueError("old PVC binding unverified; writes remain blocked")
    doc = json.loads(q.stdout); spec = doc.get("spec", {}); status = doc.get("status", {})
    if spec.get("volumeName") != args.old_pv or status.get("phase") != "Bound":
        raise ValueError("old PVC is not bound to the retained source; writes remain blocked")
    return {"status": "ABORTED_AND_OLD_BINDING_VERIFIED", "policy": r.stdout.strip()}

def main():
    ap=argparse.ArgumentParser(); sub=ap.add_subparsers(dest="cmd", required=True)
    c=sub.add_parser("copy"); c.add_argument("--source",required=True); c.add_argument("--target",required=True); c.add_argument("--checkpoint",required=True); c.add_argument("--execute",action="store_true")
    s=sub.add_parser("switch"); s.add_argument("--owner",default=ADMIN); s.add_argument("--w2-cli",required=True); s.add_argument("--target",required=True); s.add_argument("--execute",action="store_true")
    a=sub.add_parser("abort"); a.add_argument("--owner",default=ADMIN); a.add_argument("--w2-cli",required=True); a.add_argument("--reason",required=True); a.add_argument("--kubectl",required=True); a.add_argument("--namespace",required=True); a.add_argument("--old-claim",required=True); a.add_argument("--old-pv",required=True); a.add_argument("--execute",action="store_true")
    r=sub.add_parser("retire-plan"); r.add_argument("--members",action="store_true")
    args=ap.parse_args()
    try:
        if args.cmd=="copy": out=copy(args)
        elif args.cmd=="switch": out=switch(args)
        elif args.cmd=="abort": out=abort(args)
        else: out={"status":"CHECK_ONLY","legacy_whitelist":LEGACY,"member_scopes":["coder-u-ef9e04e7-5ecd-4248-8d0f-00eaf4a11286","u-585608cacffb4ccda426cec3c4d5dd6e"],"destructive":False}
    except Exception as exc:
        print("REFUSED: "+str(exc),file=sys.stderr); return 2
    print(json.dumps(out)); return 0
if __name__=="__main__": sys.exit(main())
