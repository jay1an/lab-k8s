#!/usr/bin/env python3
"""Validate the final R33 GPU profile without applying it."""
import argparse, pathlib, re, sys

PLACEHOLDER = "sha256:" + "0" * 64
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"

def scalar(text, name, expected):
    return bool(re.search(r"(?m)^\s*" + re.escape(name) + r"\s*=\s*" + re.escape(expected) + r"\s*$", text))

def mapping(text, name):
    m = re.search(r"(?ms)^\s*" + re.escape(name) + r"\s*=\s*\{(.*?)^\s*\}", text)
    return m.group(1) if m else ""

def check(path, source, allow_placeholder=False, owner=None):
    text = pathlib.Path(path).read_text()
    problems = []
    for name, value in (("default_cpu", '"1"'), ("default_memory", '"2"'),
                        ("gpu_model", '"Tesla-T4"'), ("available_gpu_count", '1'),
                        ("gpu_pool", '"gpu-standard"'), ("default_environment", '"gpu-t4-pytorch-r33"'),
                        ("scratch_storage_class", '""')):
        if not scalar(text, name, value):
            problems.append("missing " + name)
    jupyter = mapping(text, "environment_jupyterlab")
    if not re.search(r'"gpu-t4-pytorch-r33"\s*=\s*true', jupyter):
        problems.append("GPU environment must enable Jupyter")
    public = mapping(text, "public_volume_claims")
    entries = re.findall(r'"(' + UUID + r')"\s*=\s*\[([^\]]*)\]', public)
    if len(entries) != 1:
        problems.append("exactly one approved public owner is required")
    else:
        found_owner, raw_claims = entries[0]
        claims = re.findall(r'"([a-z]+)"', raw_claims)
        if claims != ["models", "datasets"]:
            problems.append("public owner must receive exactly models,datasets")
        if owner is not None and found_owner != owner:
            problems.append("rendered profile owner does not match the requested owner")
    if PLACEHOLDER in text and not allow_placeholder:
        problems.append("BLOCKED: image digest is still the placeholder")
    if len(re.findall(r'sha256:[0-9a-f]{64}', text)) < 2:
        problems.append("profile needs pinned image digests")
    main_path = pathlib.Path(source) / "main.tf"
    if not main_path.is_file():
        problems.append("source module main.tf is missing: " + str(main_path))
    else:
        main = main_path.read_text()
        if "for_each = toset(local.public_claims)" not in main or "read_only  = true" not in main:
            problems.append("template must mount approved public claims read-only")
        if "environment_jupyterlab[local.environment]" not in main:
            problems.append("template must use the environment Jupyter capability map")
    return problems

def main():
    here = pathlib.Path(__file__).resolve()
    default_source = here.parents[2] / "coder-pilot/workspace"
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default=str(default_source / "profiles/gpu-t4-r33.tfvars"))
    ap.add_argument("--source", default=str(default_source),
                    help="workspace module directory containing main.tf")
    ap.add_argument("--owner", help="optional expected approved owner UUID")
    ap.add_argument("--allow-placeholder", action="store_true")
    a = ap.parse_args()
    problems = check(a.profile, a.source, a.allow_placeholder, a.owner)
    if problems:
        print("; ".join(problems), file=sys.stderr)
        return 2
    print("GPU profile OK: 1 T4, 1vCPU/2GiB, 1 whole card, no scratch")
    return 0
if __name__ == "__main__":
    sys.exit(main())
