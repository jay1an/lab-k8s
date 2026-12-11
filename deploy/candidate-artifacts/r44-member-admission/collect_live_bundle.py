#!/usr/bin/env python3
"""Combine read-only kubectl JSON exports into the renderer's List input."""
import argparse, json
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--deployment",required=True); ap.add_argument("--webhooks",required=True)
    ap.add_argument("--policies",required=True); ap.add_argument("--out",required=True)
    a=ap.parse_args()
    dep=json.load(open(a.deployment)); wh=json.load(open(a.webhooks)); pol=json.load(open(a.policies))
    def items(doc):
        if doc.get("kind")=="List": return doc.get("items",[])
        return [doc] if doc.get("kind") else []
    all_items=[]
    all_items.extend(items(dep)); all_items.extend(items(wh)); all_items.extend(items(pol))
    json.dump({"apiVersion":"v1","kind":"List","items":all_items},open(a.out,"w"),indent=2)
    print(a.out)
if __name__=="__main__": main()
