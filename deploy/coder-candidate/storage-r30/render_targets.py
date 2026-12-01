#!/usr/bin/env python3
"""Render current Home targets from a trusted Policy/PV export.

Input schema (lab.r30.observer.targets.v1):
  {"source": "policy+current-pv", "homes": [
    {"owner_id", "backend_kind": "nfs|longhorn", "volume": "...",
     "namespace": "...", "claim": "...", "project_id": 100000}]}
Only current backend/volume rows are emitted. No user-supplied path/project.
"""
import argparse, json, pathlib, re, sys
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
DN = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?$")
PV = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")

def render(doc):
    if doc.get("source") != "policy+current-pv":
        raise ValueError("targets must come from trusted Policy + current PV export")
    homes = doc.get("homes")
    if not isinstance(homes, list) or not 1 <= len(homes) <= 20:
        raise ValueError("homes must be a bounded non-empty list")
    nfs, longhorn, seen = {}, {}, set()
    for h in homes:
        owner = h.get("owner_id")
        if not isinstance(owner, str) or not UUID.match(owner) or owner in seen:
            raise ValueError("owner IDs must be distinct canonical UUIDs")
        seen.add(owner)
        backend = h.get("backend_kind")
        volume = h.get("volume")
        if not isinstance(volume, str) or not PV.match(volume):
            raise ValueError("volume must be the registered current PV/volume")
        if backend == "nfs":
            project = h.get("project_id")
            if isinstance(project, bool) or not isinstance(project, int) or project <= 0:
                raise ValueError("NFS target requires a positive registered project_id")
            nfs[owner] = {"project_id": project, "binding": {"volume": volume}}
        elif backend == "longhorn":
            ns, claim = h.get("namespace"), h.get("claim")
            if not isinstance(ns, str) or not DN.match(ns) or not isinstance(claim, str) or not DN.match(claim):
                raise ValueError("Longhorn target requires trusted namespace/claim")
            longhorn[owner] = {"binding": {"namespace": ns, "claim": claim, "volume": volume}}
        else:
            raise ValueError("unsupported backend_kind")
    return nfs, longhorn

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    try:
        doc = json.loads(open(a.input, encoding="utf-8").read())
        nfs, longhorn = render(doc)
        out = pathlib.Path(a.outdir)
        out.mkdir(parents=True, exist_ok=True, mode=0o700)
        for name, users in (("registry-nfs.json", nfs), ("registry-longhorn.json", longhorn)):
            path = out / name
            path.write_text(json.dumps({"version": 1, "users": users}, indent=2) + "\n")
            path.chmod(0o600)
    except Exception as exc:
        print(json.dumps({"decision": "REFUSED", "reason": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps({"decision": "READY", "nfs": len(nfs), "longhorn": len(longhorn)}))
    return 0

if __name__ == "__main__":
    sys.exit(main())
