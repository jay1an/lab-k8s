#!/usr/bin/env python3
"""Generate tiny local linux/amd64 image fixtures for W1/W2 integration samples.

These are test/sample images only; they are not intended to run real workloads.
No image is pulled, built with Docker, executed or published by this module.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import pathlib
import tarfile
import time
from email.utils import formatdate

from imagecheck import OCI_CONFIG, OCI_LAYER_TAR, OCI_MANIFEST, make_oci_archive


def _tar_add(archive: tarfile.TarFile, name: str, data: bytes, mode: int = 0o644) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = mode
    info.mtime = 0
    archive.addfile(info, io.BytesIO(data))


def layer_tar(*, include_shell: bool = True, padding: int = 0, dangerous_name: str | None = None) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as archive:
        if include_shell:
            _tar_add(archive, "bin/sh", b"#!/bin/sh\nexit 0\n", 0o755)
        if padding > 0:
            # A regular file large enough to force multiple 8 MiB HTTP chunks.
            _tar_add(archive, "opt/lab-padding.bin", b"\0" * padding, 0o644)
        if dangerous_name:
            _tar_add(archive, dangerous_name, b"unsafe", 0o644)
    return out.getvalue()


def image_config(layer_tars: list[bytes], *, user: str = "1000:1000",
                 env: list[str] | None = None, labels: dict | None = None,
                 architecture: str = "amd64", os_name: str = "linux") -> dict:
    return {
        "architecture": architecture,
        "os": os_name,
        "created": "2026-01-01T00:00:00Z",
        "config": {
            "User": user,
            "Env": env if env is not None else ["PATH=/usr/bin:/bin"],
            "Cmd": ["/bin/sh"],
            "Labels": labels or {"lab.jupyter": "false"},
        },
        "rootfs": {"type": "layers", "diff_ids": ["sha256:" + hashlib.sha256(layer).hexdigest() for layer in layer_tars]},
    }


def write_oci(output: pathlib.Path, *, padding: int = 0, compress: bool = False,
              user: str = "1000:1000", env: list[str] | None = None) -> str:
    layers = [layer_tar(padding=padding)]
    config = image_config(layers, user=user, env=env)
    digest, _ = make_oci_archive(output, config, [("layer", layers[0])], compress_layers=compress)
    return digest


def write_docker_save(output: pathlib.Path, *, padding: int = 0, user: str = "1000:1000") -> str:
    layer = layer_tar(padding=padding)
    config = image_config([layer], user=user)
    layer_name = "layer.tar"
    config_name = "config.json"
    manifest = [{"Config": config_name, "RepoTags": ["lab.local/r57-sample:latest"], "Layers": [layer_name]}]
    with tarfile.open(output, "w") as archive:
        _tar_add(archive, config_name, json.dumps(config, separators=(",", ":")).encode())
        _tar_add(archive, layer_name, layer)
        _tar_add(archive, "manifest.json", json.dumps(manifest, separators=(",", ":")).encode())
    # Canonical digest is the normalized OCI manifest digest, not the file hash.
    from imagecheck import Limits, validate_and_normalize_archive
    import tempfile
    with tempfile.TemporaryDirectory(prefix="r57-sample-") as work:
        return validate_and_normalize_archive(output, pathlib.Path(work), Limits()).digest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--format", choices=("oci", "docker"), default="oci")
    ap.add_argument("--output", required=True, type=pathlib.Path)
    ap.add_argument("--padding", type=int, default=0)
    ap.add_argument("--compress", action="store_true")
    args = ap.parse_args(argv)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.format == "oci":
        digest = write_oci(args.output, padding=args.padding, compress=args.compress)
    else:
        digest = write_docker_save(args.output, padding=args.padding)
    print(json.dumps({"file": str(args.output), "size": args.output.stat().st_size, "digest": digest}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
