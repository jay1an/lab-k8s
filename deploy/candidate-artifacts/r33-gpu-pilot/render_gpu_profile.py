#!/usr/bin/env python3
"""Render the final GPU tfvars from a base profile; no apply."""
import argparse, pathlib, re, sys, uuid
HERE=pathlib.Path(__file__).resolve()
DEFAULT=HERE.parents[2]/"coder-pilot/workspace/profiles/gpu-t4-r33.tfvars"

def render(base, owner, image, out):
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", owner):
        raise ValueError("owner must be a canonical UUID")
    if not re.search(r"@sha256:[0-9a-f]{64}$", image):
        raise ValueError("image must be digest-pinned")
    text=pathlib.Path(base).read_text()
    text=re.sub(r'public_volume_claims = \{[^}]*\}', 'public_volume_claims = {\n  "'+owner+'" = ["models", "datasets"]\n}', text, count=1)
    text=text.replace("lab.local/gpu-t4-pytorch@sha256:"+"0"*64, image)
    if "0"*64 in text:
        raise ValueError("base profile still has a placeholder digest")
    pathlib.Path(out).write_text(text)
    return text

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--owner",required=True); ap.add_argument("--image",required=True); ap.add_argument("--base",default=str(DEFAULT)); ap.add_argument("--out",required=True); a=ap.parse_args()
    try: text=render(a.base,a.owner,a.image,a.out)
    except Exception as exc: print("REFUSED: "+str(exc),file=sys.stderr); return 2
    print("rendered final GPU tfvars for "+a.owner+" -> "+a.out); return 0
if __name__=="__main__": sys.exit(main())
