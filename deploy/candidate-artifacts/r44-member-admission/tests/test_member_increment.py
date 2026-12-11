#!/usr/bin/env python3
import copy, json, pathlib, subprocess, sys, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]; S=ROOT/"render_member_patches.py"
FIX=ROOT/"tests/fixtures/live-r44-baseline.json"
BASE=["11111111-1111-4111-8111-111111111111","22222222-2222-4222-8222-222222222222","33333333-3333-4333-8333-333333333333","44444444-4444-4444-8444-444444444444"]
NEW="55555555-5555-4555-8555-555555555555"
sys.path.insert(0,str(ROOT)); import apply_patches
import render_member_patches

def render(extra=()):
    with tempfile.TemporaryDirectory() as d:
        out=pathlib.Path(d)/"patches.json"
        args=[sys.executable,str(S),"--bundle",str(FIX),"--new-owner",NEW,"--out",str(out)]
        for o in BASE: args += ["--existing-owner",o]
        r=subprocess.run(args+list(extra),capture_output=True,text=True,timeout=10)
        return r, (json.load(open(out)) if out.exists() else None)

def object_by_kind(items,kind):
    return [x for x in items if x["kind"]==kind]

def test_exact_rollback():
    fixture = json.loads(FIX.read_text())
    # Live selectors need not have the same order as the Runtime argument.
    for obj in fixture["items"]:
        locations = []
        render_member_patches.walk_owner_selectors(obj, [], locations)
        for _, values in locations:
            values.reverse()
    original = copy.deepcopy(fixture)
    bundle = render_member_patches.render(fixture, BASE, NEW)
    assert bundle["patches"][0]["kind"] == "ValidatingWebhookConfiguration"
    assert bundle["rollback"][0]["kind"] == "Deployment"

    def run(entries):
        for entry in entries:
            obj = next(x for x in fixture["items"] if x["metadata"]["name"] == entry["name"])
            assert apply_patches.plan(obj, entry) == "apply"
            for op in entry["patch"]:
                if op["op"] == "test":
                    assert apply_patches.value_at(obj, op["path"]) == op["value"]
                else:
                    parent, name = op["path"].rsplit("/", 1)
                    node = apply_patches.value_at(obj, parent)
                    node[int(name) if isinstance(node, list) else name] = op["value"]
            assert apply_patches.plan(obj, entry) == "skip"

    for entry in bundle["rollback"]:
        assert entry["patch"][0] == {"op": "test", "path": "/metadata/uid", "value": entry["uid"]}
    run(bundle["patches"])
    run(bundle["rollback"])
    assert fixture == original


def main():
    test_exact_rollback()
    r,doc=render(); assert r.returncode==0,r.stderr
    assert len(doc["patches"])==4
    assert {x["kind"] for x in doc["patches"]}=={"Deployment","ValidatingWebhookConfiguration","ValidatingAdmissionPolicy"}
    for p in doc["patches"]:
        assert p["uid"] and "uid" in p["patch"][0]["path"]
    # Original four remain and only the one arg/selector paths are replaced.
    dep=[p for p in doc["patches"] if p["kind"]=="Deployment"][0]
    assert dep["new"]==BASE+[NEW] and dep["old"]==BASE
    # Simulate apply, partial resume, unrelated field preservation and stale UID.
    items=json.load(open(FIX))["items"]
    for p in doc["patches"]:
        obj=next(x for x in items if x["kind"]==p["kind"] and x["metadata"]["name"]==p["name"])
        assert apply_patches.plan(obj,p)=="apply"
    patched=copy.deepcopy(items)
    # Apply one object's replace ops manually; unrelated annotation remains.
    for p in doc["patches"][:2]:
        obj=next(x for x in patched if x["kind"]==p["kind"] and x["metadata"]["name"]==p["name"])
        for op in p["patch"]:
            if op["op"]=="replace":
                def set_ptr(root, pointer, value):
                    cur=root; parts=pointer.strip("/").split("/")
                    for part in parts[:-1]:
                        part=part.replace("~1","/").replace("~0","~")
                        cur=cur[int(part)] if isinstance(cur,list) else cur[part]
                    last=parts[-1].replace("~1","/").replace("~0","~")
                    if isinstance(cur,list): cur[int(last)]=value
                    else: cur[last]=value
                set_ptr(obj,op["path"],op["value"])
    for p in doc["patches"]:
        obj=next(x for x in patched if x["kind"]==p["kind"] and x["metadata"]["name"]==p["name"])
        state=apply_patches.plan(obj,p)
        assert state in ("skip","apply"), state
    stale=copy.deepcopy(items); stale[0]["metadata"]["uid"]="other-uid"
    assert apply_patches.plan(stale[0],doc["patches"][0])=="conflict-uid"
    # Duplicate / drift / bad shape fail.
    assert render(("--existing-owner",BASE[0]))[0].returncode!=0
    assert render(("--new-owner",BASE[0]))[0].returncode!=0
    bad=json.load(open(FIX)); bad["items"][1]["webhooks"][0]["namespaceSelector"]["matchLabels"]["lab.example/managed-by"]="other"
    with tempfile.TemporaryDirectory() as d:
        bp=pathlib.Path(d)/"bad.json"; bp.write_text(json.dumps(bad)); op=pathlib.Path(d)/"o.json"
        args=[sys.executable,str(S),"--bundle",str(bp),"--new-owner",NEW,"--out",str(op)]
        for o in BASE: args += ["--existing-owner",o]
        assert subprocess.run(args,capture_output=True).returncode!=0
    print("member patch OK: per-object UID-guarded patches, 4->5, resume/stale/drift rejected")
if __name__=="__main__": main()
