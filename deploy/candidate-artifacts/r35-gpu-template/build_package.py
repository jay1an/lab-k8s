#!/usr/bin/env python3
"""Build the importable independent GPU template tar (excludes Terraform state)."""
import argparse, hashlib, pathlib, tarfile
ROOT = pathlib.Path(__file__).resolve().parent
EXCLUDE = {".terraform", ".terraform.lock.hcl", "__pycache__"}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist" / "r35-gpu-template.tar.gz"))
    a = ap.parse_args()
    out = pathlib.Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out, "w:gz") as tar:
        for path in sorted(ROOT.rglob("*")):
            rel = path.relative_to(ROOT)
            if any(part in EXCLUDE for part in rel.parts) or path.suffix in (".tfstate", ".tfstate.backup"):
                continue
            if path.is_file():
                tar.add(path, arcname=str(rel))
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"{out}\nsha256:{digest}")
if __name__ == "__main__": main()
