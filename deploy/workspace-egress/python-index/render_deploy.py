#!/usr/bin/env python3
"""Render build-only or final deployment files with verified image digests.

Build mode needs only the base image digest. It writes a Dockerfile plus the
service.py source and an explicit build-context marker, and deliberately does
not write manifests or NetworkPolicies.

Deploy mode requires both the base and the application image digests. It
rejects placeholders, uppercase/short digests, and any remaining
REPLACE_WITH_VERIFIED_DIGEST marker. It does not build or publish an image and
does not apply anything to a cluster.
"""
from __future__ import annotations
import argparse
import json
import pathlib
import re
import shutil

ROOT = pathlib.Path(__file__).resolve().parent
PLACEHOLDER = "REPLACE_WITH_VERIFIED_DIGEST"
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
DEPLOY_FILES = ("manifests.yaml", "networkpolicies.yaml")


def digest(value: str, label: str) -> str:
    if value == PLACEHOLDER or not DIGEST_RE.fullmatch(value):
        raise ValueError(f"{label} must be sha256:<64 lowercase hex>, not a placeholder")
    return value


def _rendered_dockerfile(base_digest: str) -> str:
    dockerfile = (ROOT / "Dockerfile").read_text()
    dockerfile = dockerfile.replace(f"sha256:{PLACEHOLDER}", base_digest)
    if PLACEHOLDER in dockerfile:
        raise ValueError(f"rendered Dockerfile still contains {PLACEHOLDER}")
    if "COPY service.py /app/service.py" not in dockerfile:
        raise ValueError("Dockerfile must copy service.py as /app/service.py")
    return dockerfile


def _write_build_context(output_dir: pathlib.Path, dockerfile: str) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "Dockerfile").write_text(dockerfile)
    # COPY service.py must resolve relative to this directory when it is used
    # as the Docker build context.
    shutil.copy2(ROOT / "service.py", output_dir / "service.py")
    context = {
        "mode": "build",
        "context": ".",
        "dockerfile": "Dockerfile",
        "copy_sources": ["service.py"],
        "deployment_manifests": False,
    }
    (output_dir / "build-context.json").write_text(json.dumps(context, indent=2) + "\n")


def render_build(base_digest: str, output_dir: pathlib.Path) -> None:
    base_digest = digest(base_digest, "base image digest")
    for name in DEPLOY_FILES:
        if (output_dir / name).exists():
            raise ValueError(f"build-only output directory already contains {name}; use a new empty directory")
    dockerfile = _rendered_dockerfile(base_digest)
    _write_build_context(output_dir, dockerfile)


def render(base_digest: str, app_digest: str, output_dir: pathlib.Path) -> None:
    base_digest = digest(base_digest, "base image digest")
    app_digest = digest(app_digest, "application image digest")
    dockerfile = _rendered_dockerfile(base_digest)
    manifest = (ROOT / "manifests.yaml").read_text().replace(f"sha256:{PLACEHOLDER}", app_digest)
    for name, text in (("Dockerfile", dockerfile), ("manifests.yaml", manifest)):
        if PLACEHOLDER in text:
            raise ValueError(f"rendered {name} still contains {PLACEHOLDER}")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "Dockerfile").write_text(dockerfile)
    shutil.copy2(ROOT / "service.py", output_dir / "service.py")
    (output_dir / "manifests.yaml").write_text(manifest)
    shutil.copy2(ROOT / "networkpolicies.yaml", output_dir / "networkpolicies.yaml")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-image-digest", required=True)
    ap.add_argument("--app-image-digest", default=None,
                    help="required for final deployment mode; omit for a build-only context")
    ap.add_argument("--output-dir", required=True, type=pathlib.Path)
    args = ap.parse_args(argv)
    try:
        if args.app_image_digest is None:
            render_build(args.base_image_digest, args.output_dir)
        else:
            render(args.base_image_digest, args.app_image_digest, args.output_dir)
    except ValueError as exc:
        ap.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
