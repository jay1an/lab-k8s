#!/usr/bin/env python3
import copy, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import render_targets as R
BASE = {"source": "policy+current-pv", "homes": [
    {"owner_id": "11111111-1111-4111-8111-111111111111", "backend_kind": "nfs",
     "volume": "home-r8admin", "project_id": 100000},
    {"owner_id": "22222222-2222-4222-8222-222222222222", "backend_kind": "longhorn",
     "volume": "pvc-aaaa", "namespace": "coder-u-22222222-2222-4222-8222-222222222222",
     "claim": "home-22222222222242228222222222222222"},
    {"owner_id": "33333333-3333-4333-8333-333333333333", "backend_kind": "longhorn",
     "volume": "pvc-bbbb", "namespace": "coder-u-33333333-3333-4333-8333-333333333333",
     "claim": "home-33333333333343338333333333333333"},
]}
def main():
    nfs, lh = R.render(BASE)
    assert len(nfs) == 1 and len(lh) == 2
    assert nfs["11111111-1111-4111-8111-111111111111"]["binding"]["volume"] == "home-r8admin"
    for name, mutate in [
        ("bad owner", lambda d: d["homes"][0].update(owner_id="x")),
        ("duplicate", lambda d: d["homes"][1].update(owner_id=d["homes"][0]["owner_id"])),
        ("bad backend", lambda d: d["homes"][0].update(backend_kind="other")),
        ("nfs missing project", lambda d: d["homes"][0].pop("project_id")),
        ("longhorn missing claim", lambda d: d["homes"][1].pop("claim")),
        ("wrong source", lambda d: d.update(source="manual")),
    ]:
        doc = copy.deepcopy(BASE); mutate(doc)
        try: R.render(doc)
        except ValueError: continue
        raise AssertionError(name + " was accepted")
    print("target renderer OK: current backend filter, bounded identity validation")
if __name__ == "__main__": main()
