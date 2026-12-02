#!/usr/bin/env python3
"""Validate the R33 single-T4 profile without applying it."""
import argparse, pathlib, re, sys
PLACEHOLDER = "sha256:" + "0" * 64
def check(path, allow_placeholder=False):
    text = pathlib.Path(path).read_text()
    problems = []
    required = {
        "default_cpu": 'default_cpu            = "1"',
        "default_memory": 'default_memory         = "2"',
        "gpu_model": 'gpu_model              = "Tesla-T4"',
        "available_gpu_count": 'available_gpu_count    = 1',
        "gpu_pool": 'gpu_pool               = "gpu-standard"',
        "environment": 'default_environment    = "gpu-t4-pytorch-r33"',
    }
    for name, line in required.items():
        if line not in text:
            problems.append("missing " + name)
    for name in ("models", "datasets"):
        if ('"models"' in text or '"datasets"' in text) and 'public_volume_claims' not in text:
            problems.append("public claims must be admin-only")
    if "scratch_storage_class  = \"\"" not in text:
        problems.append("scratch must stay disabled")
    if PLACEHOLDER in text and not allow_placeholder:
        problems.append("BLOCKED: image digest is still the placeholder")
    if len(re.findall(r'sha256:[0-9a-f]{64}', text)) < 2:
        problems.append("profile needs pinned image digests")
    return problems

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=str(pathlib.Path(__file__).with_name("gpu-t4-r33.tfvars")))
    ap.add_argument("--allow-placeholder", action="store_true")
    a = ap.parse_args()
    problems = check(a.profile, a.allow_placeholder)
    if problems:
        print("; ".join(problems), file=sys.stderr)
        return 2
    print("GPU profile OK: 1 T4, 1vCPU/2GiB, 1 whole card, no scratch")
    return 0
if __name__ == "__main__":
    sys.exit(main())
