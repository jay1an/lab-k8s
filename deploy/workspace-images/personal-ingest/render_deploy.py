#!/usr/bin/env python3
"""Render the R57 build/deploy files with verified base/application digests.

No image is built or published and nothing is applied to a cluster.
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


def render(base: str, app: str, output_dir: pathlib.Path) -> None:
    base, app = digest(base, "base image digest"), digest(app, "application image digest")
    dockerfile = (ROOT / "Dockerfile").read_text().replace(f"sha256:{PLACEHOLDER}", base)
    manifest = (ROOT / "manifests.yaml").read_text().replace(f"sha256:{PLACEHOLDER}", app)
    for name, text in (("Dockerfile", dockerfile), ("manifests.yaml", manifest)):
        if PLACEHOLDER in text:
            raise ValueError(f"rendered {name} still contains {PLACEHOLDER}")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "Dockerfile").write_text(dockerfile)
    (output_dir / "manifests.yaml").write_text(manifest)
    shutil.copy2(ROOT / "networkpolicy.yaml", output_dir / "networkpolicy.yaml")
    for name in ("service.py", "imagecheck.py", "registry.py"):
        shutil.copy2(ROOT / name, output_dir / name)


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
