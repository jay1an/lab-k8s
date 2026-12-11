#!/usr/bin/env python3
"""Fail closed unless the exact template version and new host are registered."""
import argparse, json, pathlib, re, sys
HERE=pathlib.Path(__file__).resolve().parent
uuid=re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--template",required=True); ap.add_argument("--version",required=True)
    ap.add_argument("--host",required=True); ap.add_argument("--map",default=str(HERE/"template-versions.required.json"))
    ap.add_argument("--allow-test",action="store_true",help="accept the synthetic example mapping only in tests")
    a=ap.parse_args(); reg=json.load(open(a.map))
    if reg.get("test_only") and not a.allow_test:
        sys.exit("synthetic example mapping cannot authorize a release")
    if a.template not in reg: sys.exit(f"unknown template {a.template}")
    e=reg[a.template]
    if not uuid.match(a.version) or a.version not in e["allowed_versions"]: sys.exit("template version is not registered")
    if a.host != e["access_host"]: sys.exit("access host is not the registered new host")
    print(f"release gate OK: {a.template} {a.version} {a.host}")
if __name__=="__main__": main()
