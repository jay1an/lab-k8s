#!/usr/bin/env python3
"""Render build/deployment files from explicit, verified image digests.

This deliberately refuses placeholders, uppercase/short digests, and any
remaining REPLACE_WITH_VERIFIED_DIGEST marker. It does not build or publish an
image and does not apply anything to a cluster.
"""
from __future__ import annotations
import argparse
import pathlib
import re
import shutil

ROOT = pathlib.Path(__file__).resolve().parent
PLACEHOLDER = "REPLACE_WITH_VERIFIED_DIGEST"
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")


def digest(value: str, label: str) -> str:
    if value == PLACEHOLDER or not DIGEST_RE.fullmatch(value):
        raise ValueError(f"{label} must be sha256:<64 lowercase hex>, not a placeholder")
    return value


def render(base_digest: str, app_digest: str, output_dir: pathlib.Path) -> None:
    base_digest = digest(base_digest, "base image digest")
    app_digest = digest(app_digest, "application image digest")
    dockerfile = (ROOT / "Dockerfile").read_text()
    manifest = (ROOT / "manifests.yaml").read_text()
    dockerfile = dockerfile.replace(f"sha256:{PLACEHOLDER}", base_digest)
    manifest = manifest.replace(f"sha256:{PLACEHOLDER}", app_digest)
    for name, text in (("Dockerfile", dockerfile), ("manifests.yaml", manifest)):
        if PLACEHOLDER in text:
            raise ValueError(f"rendered {name} still contains {PLACEHOLDER}")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "Dockerfile").write_text(dockerfile)
    (output_dir / "manifests.yaml").write_text(manifest)
    shutil.copy2(ROOT / "networkpolicies.yaml", output_dir / "networkpolicies.yaml")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-image-digest", required=True)
    ap.add_argument("--app-image-digest", required=True)
    ap.add_argument("--output-dir", required=True, type=pathlib.Path)
    args = ap.parse_args(argv)
    try:
        render(args.base_image_digest, args.app_image_digest, args.output_dir)
    except ValueError as exc:
        ap.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
