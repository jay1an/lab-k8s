#!/usr/bin/env python3
import copy, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import render_public_nas as R
import preflight_public_nas as P
A="0afadefb-c4d5-4de1-92c0-d13f6adfdd33"; B="f3377b60-5df7-43f2-a5a4-0ae22a969654"
def main():
    docs=R.render([A,B]); assert P.validate(docs,{}) == {"pvs":4,"pvcs":4}
    pv=next(d for d in docs if d["kind"]=="PersistentVolume")
    existing={"pvs":{pv["metadata"]["name"]:{"spec":{"claimRef":{"namespace":"coder-u-"+B,"name":"models"}}}}}
    try: P.validate(docs,existing)
    except ValueError: pass
    else: raise AssertionError("existing different-bound PV was overwritten")
    same={"pvs":{pv["metadata"]["name"]:copy.deepcopy(pv)},"pvcs":{}}
    assert P.validate(docs,same)["pvs"]==4
    pvc=next(d for d in docs if d["kind"]=="PersistentVolumeClaim")
    bad=copy.deepcopy(docs)
    for d in bad:
        if d["kind"]=="PersistentVolume" and d["metadata"]["name"]==pvc["spec"]["volumeName"]:
            d["spec"]["persistentVolumeReclaimPolicy"]="Delete"
    try: P.validate(bad,{})
    except ValueError: pass
    else: raise AssertionError("non-Retain PV accepted")
    print("public NAS preflight OK: claimRef, existing compat, Retain/RO checks")
if __name__=="__main__": main()
