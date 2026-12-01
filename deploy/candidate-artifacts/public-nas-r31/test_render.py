#!/usr/bin/env python3
import copy, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import render_public_nas as R
A="0afadefb-c4d5-4de1-92c0-d13f6adfdd33"; B="f3377b60-5df7-43f2-a5a4-0ae22a969654"
def main():
    docs=R.render([A,B]); assert len(docs)==8
    for d in docs:
        if d["kind"]=="PersistentVolume":
            assert d["spec"]["persistentVolumeReclaimPolicy"]=="Retain"
            assert d["spec"]["csi"]["volumeAttributes"]["server"]=="192.168.1.201"
            assert d["spec"]["csi"]["volumeAttributes"]["share"] in ("/nas/models","/nas/datasets")
            assert (d["spec"]["csi"].get("readOnly") is True) and d["spec"]["mountOptions"]==["ro"]
            ref=d["spec"]["claimRef"]; assert ref["namespace"].startswith("coder-u-") and ref["name"] in ("models","datasets")
        else:
            assert d["spec"]["accessModes"]==["ReadOnlyMany"]
            assert d["metadata"]["namespace"]=="coder-u-"+A or d["metadata"]["namespace"]=="coder-u-"+B
    for bad in ([], [A,A], [A,"bad"], [A,B,"33333333-3333-4333-8333-333333333333"]):
        try: R.render(bad)
        except ValueError: continue
        raise AssertionError("bad owners accepted")
    print("public NAS renderer OK: 2 owners x models/datasets, read-only Retain, exact .201 paths")
if __name__=="__main__": main()
