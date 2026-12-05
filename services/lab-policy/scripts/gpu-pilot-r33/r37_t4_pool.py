#!/usr/bin/env python3
"""Validate the R37 single-T4 enable/disable inputs and emit the existing seed SQL.

No database connection. Real template/user UUIDs are filled by the coordinator;
placeholder values are refused. W3 consumes --contract for pool/type/template
mapping and admission request fields.
"""
import argparse, json, sys, uuid

def qs(v):
    if not isinstance(v, str) or "\n" in v or "\r" in v:
        raise ValueError("invalid string")
    return "'" + v.replace("'", "''") + "'"

def load(path):
    cfg = json.load(open(path))
    pool, typ, tmpl, req, grant = (cfg.get(k) or {} for k in ("pool", "gpu_type", "template", "request", "grant"))
    if pool.get("id") != "gpu-standard" or pool.get("open") is not True: raise ValueError("pool must be open gpu-standard")
    if pool.get("gpu_model") != "Tesla T4": raise ValueError("pool GPU model must be Tesla T4")
    if pool.get("requires_approval_for") != ["basic"]: raise ValueError("gpu-standard requires basic approval")
    if typ.get("type_id") != "tesla-t4-16gb" or typ.get("tier") != "standard" or typ.get("whole_card") is not True:
        raise ValueError("gpu type must be registered standard whole-card tesla-t4-16gb")
    if tmpl.get("name") != "lab-gpu-t4" or tmpl.get("pool") != "gpu-standard": raise ValueError("template mapping mismatch")
    for key in ("template_id", "template_version_id"):
        try: value = uuid.UUID(str(tmpl.get(key)))
        except ValueError: raise ValueError(key + " is not a real UUID")
        if value.int == 0: raise ValueError(key + " must not be the all-zero UUID")
    if req.get("pool") != "gpu-standard" or req.get("gpu_type_id") != "tesla-t4-16gb": raise ValueError("request pool/type mismatch")
    if req.get("cpu_millicores") != 1000 or req.get("memory_bytes") != 2147483648: raise ValueError("request must be 1 vCPU / 2 GiB")
    if req.get("gpu_standard") != 1 or req.get("max_gpu_per_workspace") != 1: raise ValueError("exactly one T4 per workspace")
    if grant.get("max_gpu_standard") != 1 or grant.get("gpu_type_id") != "tesla-t4-16gb": raise ValueError("grant max one T4")
    if grant.get("max_cpu_millicores") != 1000 or grant.get("max_memory_bytes") != 2147483648: raise ValueError("grant spec mismatch")
    return cfg, pool, tmpl

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--mode", choices=["enable", "disable", "contract"], default="contract")
    ap.add_argument("--format", choices=["json", "sql"], default="json")
    a = ap.parse_args()
    try:
        cfg, pool, tmpl = load(a.config)
        if a.mode == "contract":
            print(json.dumps({"pool": pool, "gpu_type": cfg["gpu_type"], "template": tmpl,
                              "request": cfg["request"], "grant": cfg["grant"]}, indent=2)); return
        if a.mode == "enable":
            approvals = ",".join(pool["requires_approval_for"])
            print("-- R37 enable: review-only seed through the existing candidate flow")
            print("BEGIN;")
            print("INSERT INTO resource_pools (id,display_name,open,closed_reason,gpu_model,max_lease_seconds,requires_approval_for) "
                  f"VALUES ('gpu-standard',{qs(pool['display_name'])},true,'','Tesla T4',{int(pool['max_lease_seconds'])},'{{{approvals}}}') "
                  "ON CONFLICT (id) DO UPDATE SET display_name=EXCLUDED.display_name,open=true,closed_reason='',"
                  "gpu_model=EXCLUDED.gpu_model,max_lease_seconds=EXCLUDED.max_lease_seconds,"
                  "requires_approval_for=EXCLUDED.requires_approval_for;")
            print(f"INSERT INTO pool_templates (template_id,pool_id) VALUES ({qs(tmpl['template_id'])},'gpu-standard') "
                  "ON CONFLICT (template_id) DO UPDATE SET pool_id=EXCLUDED.pool_id;")
            print("COMMIT;")
            return
        print("-- R37 disable: stop/delete any pilot workspaces first; existing grants are not silently retained.")
        print("BEGIN;")
        print("UPDATE resource_pools SET open=false,closed_reason='R37 pilot disabled' WHERE id='gpu-standard';")
        print(f"DELETE FROM pool_templates WHERE template_id={qs(tmpl['template_id'])};")
        print("COMMIT;")
    except Exception as exc:
        print("refused:", exc, file=sys.stderr); sys.exit(2)

if __name__ == "__main__": main()
