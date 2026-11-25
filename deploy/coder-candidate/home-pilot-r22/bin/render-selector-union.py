#!/usr/bin/env python3
"""Render an exact owner up-selector union from live object snapshots.

Reads three exported objects (never contacts a cluster):
  webhook.yaml          ValidatingWebhookConfiguration lab-runtime-workspace
  static-pod.yaml       ValidatingAdmissionPolicy lab-runtime-static-pod
  static-workload.yaml  ValidatingAdmissionPolicy lab-runtime-static-workload

Every one of the three webhooks and both VAP matchConstraints selectors must
already carry managed-by=lab-runtime and owner-id In <old owners>. The script
preserves every other field/expression and only appends A/B to that In list.
"""
import argparse, copy, json, re, sys
import yaml

MANAGED = "lab.example/managed-by"
OWNER = "lab.example/owner-id"
WEBHOOK_NAME = "lab-runtime-workspace"
VAP_NAMES = ("lab-runtime-static-pod", "lab-runtime-static-workload")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")

def refuse(msg):
    print(json.dumps({"decision": "REFUSED", "reason": msg}, ensure_ascii=False))
    return 2

def load_docs(path):
    with open(path, encoding="utf-8") as fh:
        return [d for d in yaml.safe_load_all(fh) if isinstance(d, dict)]

def owner_expr(selector, where):
    if not isinstance(selector, dict):
        raise ValueError(f"{where}: namespaceSelector is missing")
    labels = selector.get("matchLabels", {})
    exprs = selector.get("matchExpressions", []) or []
    managed = labels.get(MANAGED) == "lab-runtime" or any(
        e.get("key") == MANAGED and e.get("operator") == "In" and "lab-runtime" in (e.get("values") or [])
        for e in exprs)
    if not managed:
        raise ValueError(f"{where}: managed-by=lab-runtime constraint is missing")
    owners = [e for e in exprs if e.get("key") == OWNER and e.get("operator") == "In"]
    if len(owners) != 1:
        raise ValueError(f"{where}: exactly one owner-id In expression is required")
    return owners[0]

def union(selector, old, add, where):
    expr = owner_expr(selector, where)
    vals = list(expr.get("values") or [])
    if set(vals) != set(old):
        raise ValueError(f"{where}: owner values are not exactly the two current owners")
    if any("*" in v for v in vals):
        raise ValueError(f"{where}: wildcard owner selector is forbidden")
    for uuid in add:
        if uuid in vals:
            raise ValueError(f"{where}: new owner already present")
        vals.append(uuid)
    updated = copy.deepcopy(selector)
    for e in updated.get("matchExpressions", []):
        if e.get("key") == OWNER and e.get("operator") == "In":
            e["values"] = vals
    return updated

def matches(selector, labels):
    for k, v in (selector.get("matchLabels") or {}).items():
        if labels.get(k) != v:
            return False
    for e in selector.get("matchExpressions") or []:
        key, op, vals = e.get("key"), e.get("operator"), e.get("values") or []
        present = key in labels
        if op == "In" and (not present or labels[key] not in vals):
            return False
        if op == "NotIn" and present and labels[key] in vals:
            return False
        if op == "Exists" and not present:
            return False
        if op == "DoesNotExist" and present:
            return False
        if op not in ("In", "NotIn", "Exists", "DoesNotExist"):
            return False
    return True

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", required=True, help="directory with the three live YAML exports")
    ap.add_argument("--old-owners", required=True, help="current two owner UUIDs, comma-separated")
    ap.add_argument("--new-owners", required=True, help="A,B UUIDs to append")
    ap.add_argument("--out", help="write rendered YAML/patches here (default: stdout plan only)")
    args = ap.parse_args()
    old = [x for x in args.old_owners.split(",") if x]
    add = [x for x in args.new_owners.split(",") if x]
    if len(old) != 2 or len(add) != 2:
        return refuse("exactly two old and two new owners are required")
    if len(set(old + add)) != 4:
        return refuse("owner UUIDs must be four distinct values")
    if any(not UUID.match(x) for x in old + add):
        return refuse("every old/new owner must be a canonical UUID")
    paths = {"webhook": "webhook.yaml", "pod": "static-pod.yaml", "workload": "static-workload.yaml"}
    try:
        docs = {}
        for key, name in paths.items():
            found = load_docs(f"{args.snapshot}/{name}")
            if len(found) != 1:
                return refuse(f"{name}: expected exactly one object")
            docs[key] = found[0]
        webhook = docs["webhook"]
        if webhook.get("kind") != "ValidatingWebhookConfiguration" or webhook.get("metadata", {}).get("name") != WEBHOOK_NAME:
            return refuse("webhook.yaml is not the lab-runtime-workspace configuration")
        if len(webhook.get("webhooks") or []) != 3:
            return refuse("the live webhook must contain exactly three webhooks")
        patches = []
        rendered = [webhook, docs["pod"], docs["workload"]]
        for i, hook in enumerate(webhook["webhooks"]):
            merged = union(hook.get("namespaceSelector"), old, add, f"webhook[{i}]")
            hook["namespaceSelector"] = merged
            patches.append({"file": "webhook.yaml", "kind": "ValidatingWebhookConfiguration",
                            "name": WEBHOOK_NAME, "path": f"/webhooks/{i}/namespaceSelector", "value": merged})
        for key, name in (("pod", VAP_NAMES[0]), ("workload", VAP_NAMES[1])):
            doc = docs[key]
            if doc.get("kind") != "ValidatingAdmissionPolicy" or doc.get("metadata", {}).get("name") != name:
                return refuse(f"{paths[key]} is not {name}")
            sel = doc.get("spec", {}).get("matchConstraints", {}).get("namespaceSelector")
            merged = union(sel, old, add, name)
            doc["spec"]["matchConstraints"]["namespaceSelector"] = merged
            patches.append({"file": paths[key], "kind": "ValidatingAdmissionPolicy",
                            "name": name, "path": "/spec/matchConstraints/namespaceSelector", "value": merged})
    except Exception as exc:
        return refuse(str(exc))

    names = {
        "old-1": {"lab.example/managed-by": "lab-runtime", "lab.example/owner-id": old[0]},
        "old-2": {"lab.example/managed-by": "lab-runtime", "lab.example/owner-id": old[1]},
        "A": {"lab.example/managed-by": "lab-runtime", "lab.example/owner-id": add[0]},
        "B": {"lab.example/managed-by": "lab-runtime", "lab.example/owner-id": add[1]},
        "other": {"lab.example/managed-by": "lab-runtime", "lab.example/owner-id": "99999999-9999-4999-8999-999999999999"},
        "no-owner": {"lab.example/managed-by": "lab-runtime"},
        "infra": {"kubernetes.io/metadata.name": "kube-system"},
    }
    selectors = [h["namespaceSelector"] for h in rendered[0]["webhooks"]]
    selectors += [rendered[1]["spec"]["matchConstraints"]["namespaceSelector"],
                  rendered[2]["spec"]["matchConstraints"]["namespaceSelector"]]
    matrix = {}
    for label, labels in names.items():
        matrix[label] = [matches(sel, labels) for sel in selectors]
    # The seven scopes must agree: old/A/B true, other/no-owner/infra false.
    expected = {"old-1": True, "old-2": True, "A": True, "B": True,
                "other": False, "no-owner": False, "infra": False}
    for label, want in expected.items():
        if any(result != want for result in matrix[label]):
            return refuse(f"selector matrix mismatch for {label}: {matrix[label]}")
    plan = {"decision": "READY", "old": old, "add": add,
            "scope_count": len(selectors), "matrix": matrix, "patches": patches}
    if args.out:
        import os
        os.makedirs(args.out, exist_ok=True)
        with open(os.path.join(args.out, "rendered.yaml"), "w", encoding="utf-8") as fh:
            yaml.safe_dump_all(rendered, fh, sort_keys=False)
        webhook_patches = [p for p in patches if p["file"] == "webhook.yaml"]
        with open(os.path.join(args.out, "webhook-patch.json"), "w", encoding="utf-8") as fh:
            json.dump([{"op": "replace", "path": p["path"], "value": p["value"]} for p in webhook_patches], fh, indent=2)
        with open(os.path.join(args.out, "static-pod-patch.json"), "w", encoding="utf-8") as fh:
            json.dump([{"op": "replace", "path": p["path"], "value": p["value"]}
                       for p in patches if p["file"] == "static-pod.yaml"], fh, indent=2)
        with open(os.path.join(args.out, "static-workload-patch.json"), "w", encoding="utf-8") as fh:
            json.dump([{"op": "replace", "path": p["path"], "value": p["value"]}
                       for p in patches if p["file"] == "static-workload.yaml"], fh, indent=2)
        with open(os.path.join(args.out, "apply-commands.txt"), "w", encoding="utf-8") as fh:
            fh.write("kubectl patch validatingwebhookconfiguration lab-runtime-workspace --type=json --patch-file webhook-patch.json\n")
            fh.write("kubectl patch validatingadmissionpolicy lab-runtime-static-pod --type=json --patch-file static-pod-patch.json\n")
            fh.write("kubectl patch validatingadmissionpolicy lab-runtime-static-workload --type=json --patch-file static-workload-patch.json\n")
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
