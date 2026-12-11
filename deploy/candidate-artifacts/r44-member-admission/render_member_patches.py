#!/usr/bin/env python3
"""Render per-object, field-limited JSON Patches for the first CPU member.

Patch tests UID and the original owner field value. Only the Runtime
--pilot-owners arg and the five owner-id namespace selector values change.
"""
import argparse, copy, json, pathlib, re, sys

OWNER = "lab.example/owner-id"
DEPLOYMENT = ("lab-runtime", "lab-runtime-system")
VWC_NAME = "lab-runtime-workspace"
VAP_NAMES = {"lab-runtime-static-pod", "lab-runtime-static-workload"}

def canonical(v, label):
    if not re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", v or ""):
        raise ValueError(label + " must be a canonical UUID")
    if set(v) == {"0"}: raise ValueError(label + " must be nonzero")
    return v

def ptr(path): return "/" + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in path)

def walk_owner_selectors(node, path, out):
    if isinstance(node, dict):
        if node.get("key") == OWNER:
            if node.get("operator") != "In" or not isinstance(node.get("values"), list):
                raise ValueError("owner selector must be In with a values array")
            out.append((path + ["values"], node["values"]))
        for k, v in node.items(): walk_owner_selectors(v, path + [k], out)
    elif isinstance(node, list):
        for i, v in enumerate(node): walk_owner_selectors(v, path + [i], out)

def objects(doc):
    items = doc.get("items") if doc.get("kind") == "List" else doc
    if not isinstance(items, list): raise ValueError("bundle must be a List/items array")
    dep = [x for x in items if x.get("kind") == "Deployment" and x.get("metadata", {}).get("name") == DEPLOYMENT[0]]
    vwc = [x for x in items if x.get("kind") == "ValidatingWebhookConfiguration" and x.get("metadata", {}).get("name") == VWC_NAME]
    vaps = [x for x in items if x.get("kind") == "ValidatingAdmissionPolicy" and x.get("metadata", {}).get("name") in VAP_NAMES]
    if len(dep) != 1 or len(vwc) != 1 or len(vaps) != 2 or {x["metadata"]["name"] for x in vaps} != VAP_NAMES:
        raise ValueError("bundle must contain exactly lab-runtime Deployment, lab-runtime-workspace VWC and two named static policies")
    if dep[0].get("metadata", {}).get("namespace") != DEPLOYMENT[1]:
        raise ValueError("lab-runtime Deployment namespace mismatch")
    if not all(x.get("metadata", {}).get("labels", {}).get("app.kubernetes.io/name") == "lab-runtime" for x in [dep[0], vwc[0], *vaps]):
        raise ValueError("admission objects must be labelled app.kubernetes.io/name=lab-runtime")
    return dep[0], vwc[0], vaps

def owners_arg(dep):
    args = dep.get("spec", {}).get("template", {}).get("spec", {}).get("containers", [{}])[0].get("args", [])
    hits = [(i, a) for i, a in enumerate(args) if isinstance(a, str) and a.startswith("--pilot-owners=")]
    if len(hits) != 1: raise ValueError("exactly one --pilot-owners argument is required")
    i, arg = hits[0]
    vals = [v.strip() for v in arg.split("=", 1)[1].split(",") if v.strip()]
    if len(vals) != 4 or len(set(vals)) != 4: raise ValueError("Runtime must have exactly four distinct owners")
    return i, args, vals

def make_patch(obj, old, new, kind):
    uid = obj.get("metadata", {}).get("uid")
    if not uid: raise ValueError(f"{kind} has no UID; use a live export")
    path = ["metadata", "uid"]
    if kind == "Deployment":
        i, args, owners = owners_arg(obj)
        arg_path = ["spec", "template", "spec", "containers", 0, "args", i]
        return {"kind": kind, "name": obj["metadata"]["name"],
                "namespace": obj["metadata"].get("namespace"),
                "uid": uid, "patch": [
                    {"op": "test", "path": ptr(path), "value": uid},
                    {"op": "test", "path": ptr(arg_path), "value": args[i]},
                    {"op": "replace", "path": ptr(arg_path),
                     "value": args[i] + "," + new}],
                "old": old, "new": old + [new]}
    selectors = []
    walk_owner_selectors(obj, [], selectors)
    # Every owner namespaceSelector must carry the managed-by marker.
    def check_managed(node):
        if isinstance(node, dict):
            if any(x.get("key") == OWNER for x in node.get("matchExpressions", []) if isinstance(x, dict)):
                if node.get("matchLabels", {}).get("lab.example/managed-by") != "lab-runtime":
                    raise ValueError("owner selector is missing lab.example/managed-by=lab-runtime")
            for v in node.values(): check_managed(v)
        elif isinstance(node, list):
            for v in node: check_managed(v)
    check_managed(obj)
    if len(selectors) != (3 if kind == "ValidatingWebhookConfiguration" else 1):
        raise ValueError(f"{kind} must have the expected owner selectors")
    ops = [{"op": "test", "path": ptr(path), "value": uid}]
    for p, values in selectors:
        if len(values) != len(old) or set(values) != set(old):
            raise ValueError("owner selector does not match the four existing owners")
        ops += [{"op": "test", "path": ptr(p), "value": values},
                {"op": "replace", "path": ptr(p), "value": [*values, new]}]
    return {"kind": kind, "name": obj["metadata"]["name"], "uid": uid,
            "patch": ops, "old": old, "new": old + [new]}

def render(doc, existing, new):
    if len(existing) != 4 or len(set(existing)) != 4: raise ValueError("four distinct existing owners required")
    for i, v in enumerate(existing): canonical(v, f"existing[{i}]")
    canonical(new, "new")
    if new in existing: raise ValueError("new owner already exists")
    dep, vwc, vaps = objects(doc)
    _, _, dep_owners = owners_arg(dep)
    if set(dep_owners) != set(existing): raise ValueError("Runtime owners differ from supplied existing owners")
    # Admission objects first; Runtime last. Rollback is the exact reverse.
    patches = [make_patch(vwc, existing, new, "ValidatingWebhookConfiguration")]
    patches += [make_patch(v, existing, new, "ValidatingAdmissionPolicy") for v in vaps]
    patches += [make_patch(dep, existing, new, "Deployment")]
    rollback = []
    for p in reversed(patches):
        original = {op["path"]: op["value"] for op in p["patch"] if op["op"] == "test"}
        rb = [{"op": "test", "path": "/metadata/uid", "value": p["uid"]}]
        for op in p["patch"]:
            if op["op"] == "replace":
                path = op["path"]
                rb += [{"op": "test", "path": path, "value": op["value"]},
                       {"op": "replace", "path": path, "value": original[path]}]
        rollback.append({"kind": p["kind"], "name": p["name"], "namespace": p.get("namespace"),
                         "uid": p["uid"], "old": p["old"], "new": p["new"], "patch": rb})
    return {"version": 1, "existing_owners": existing, "new_owner": new,
            "patches": patches, "rollback": rollback}

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bundle", required=True); ap.add_argument("--new-owner", required=True)
    ap.add_argument("--existing-owner", action="append", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    try:
        doc = json.load(open(a.bundle))
        out = render(doc, a.existing_owner, a.new_owner)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print("refusing to render:", exc, file=sys.stderr); return 1
    pathlib.Path(a.out).write_text(json.dumps(out, indent=2) + "\n")
    print(f"rendered {a.out}: {len(out['patches'])} per-object patches")
    return 0
if __name__ == "__main__": sys.exit(main())
