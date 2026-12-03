#!/usr/bin/env python3
"""Emit the repository's existing seed SQL for gpu-standard + a GPU template.

Review-only. Real UUIDs are filled by the coordinator; this tool never connects
to a database. Feed the output through the existing candidate seed review/apply flow.
"""
import argparse, json, sys, uuid

def q(v):
    if not isinstance(v, str) or "\n" in v or "\r" in v: raise ValueError("invalid string")
    return "'" + v.replace("'", "''") + "'"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, help="private JSON generated from seed-gpu-pool.example.json")
    a = ap.parse_args()
    cfg = json.load(open(a.config))
    pools = cfg.get("pools") or {}
    if set(pools) != {"gpu-standard"}: raise ValueError("only gpu-standard pool may be seeded here")
    templates = cfg.get("templates") or {}
    if len(templates) != 1: raise ValueError("exactly one independent GPU template UUID is required")
    tid = next(iter(templates))
    try: uuid.UUID(tid)
    except ValueError: raise ValueError("GPU template UUID is not real")
    if templates[tid].get("pool") != "gpu-standard": raise ValueError("template pool must be gpu-standard")
    p = pools["gpu-standard"]
    approvals = sorted(p.get("requires_approval_for") or [])
    if approvals != ["basic"]: raise ValueError("gpu-standard requires approval for basic only")
    print("-- Review-only seed; run only through the existing candidate seed flow.")
    print("BEGIN;")
    print("INSERT INTO resource_pools (id, display_name, open, closed_reason, gpu_model, max_lease_seconds, requires_approval_for) "
          f"VALUES ('gpu-standard', {q(p['display_name'])}, true, '', 'Tesla T4', {int(p['max_lease_seconds'])}, "
          f"'{{{','.join(approvals)}}}') ON CONFLICT (id) DO UPDATE SET display_name=EXCLUDED.display_name, open=EXCLUDED.open;")
    print(f"INSERT INTO pool_templates (template_id, pool_id) VALUES ({q(tid)}, 'gpu-standard') "
          "ON CONFLICT (template_id) DO UPDATE SET pool_id=EXCLUDED.pool_id;")
    print("COMMIT;")

if __name__ == "__main__":
    try: main()
    except Exception as exc: print("refused:", exc, file=sys.stderr); sys.exit(2)
