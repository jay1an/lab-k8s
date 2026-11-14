#!/usr/bin/env python3
"""Assemble a reproducible Coder/telemetry runtime pack from reviewed artifacts.

The worker does not build or push images. This entry point takes the final
Linux amd64 executables and the Terraform provider mirror that integration
provides, verifies architecture and checksums, and writes a build context that
the central builder can turn into a pinned image.

    python3 build-pack.py --coder coder --terraform terraform \
        --providers provider-mirror --output /srv/lab-platform/runtime-pack-<rev> \
        --image-ref registry.lab.internal/coder-runtime:<rev>

    python3 build-pack.py --verify /srv/lab-platform/runtime-pack-<rev>

It refuses to write into the repository or an existing directory, and it never
downloads anything.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys

ROOT = Path(__file__).resolve().parents[3]
PROTECTED = {ROOT, ROOT / "target"}


def digest(path):
    sha = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def elf_amd64(path):
    data = Path(path).read_bytes()[:20]
    if len(data) < 20 or data[:4] != b"\x7fELF":
        raise ValueError("%s is not an ELF executable" % path)
    if data[4] != 2 or data[5] != 1:
        raise ValueError("%s is not a 64-bit little-endian ELF" % path)
    if int.from_bytes(data[18:20], "little") != 62:
        raise ValueError("%s is not x86-64 (found e_machine=%d)" % (path, int.from_bytes(data[18:20], "little")))
    if int.from_bytes(data[16:18], "little") not in (2, 3):
        raise ValueError("%s is not an executable" % path)


def files_under(directory):
    return sorted(path for path in Path(directory).rglob("*") if path.is_file())


def build(args):
    output = Path(args.output).resolve()
    if output.exists():
        raise ValueError("output already exists; builds are immutable")
    if any(output == protected or protected in output.parents for protected in PROTECTED):
        raise ValueError("output must not be inside the source checkout")
    for name in ("coder", "terraform"):
        elf_amd64(getattr(args, name))
    if args.candidate:
        with open(args.coder, "rb") as stream:
            if b"+lab." in stream.read(4 << 20):
                raise ValueError("candidate packs must use the official Coder binary, not the +lab customized build")
    if not Path(args.providers).is_dir():
        raise ValueError("providers must be an existing directory")

    output.mkdir(parents=True, mode=0o700)
    (output / "bin").mkdir(mode=0o755)
    shutil.copyfile(args.coder, output / "bin/coder")
    shutil.copyfile(args.terraform, output / "bin/terraform")
    os.chmod(output / "bin/coder", 0o755)
    os.chmod(output / "bin/terraform", 0o755)
    shutil.copytree(args.providers, output / "providers", symlinks=False)
    for path in files_under(output / "bin"):
        os.chmod(path, 0o755)
    for path in files_under(output / "providers"):
        # Terraform providers are executables; lock files are not. Preserve the
        # executable bit instead of flattening every provider file to 0644.
        if path.name.startswith("terraform-provider-") or path.read_bytes()[:4] == b"\x7fELF":
            os.chmod(path, 0o755)
        else:
            os.chmod(path, 0o644)

    entries = {str(path.relative_to(output)): digest(path) for path in files_under(output)}
    lines = ["%s  %s" % (value, key) for key, value in sorted(entries.items())]
    (output / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    manifest = {
        "version": 1, "platform": "linux/amd64", "imageRef": args.image_ref,
        "coderSha256": digest(output / "bin/coder"), "terraformSha256": digest(output / "bin/terraform"),
        "providersSha256": hashlib.sha256(
            json.dumps({k: v for k, v in entries.items() if k.startswith("providers/")},
                       sort_keys=True).encode()).hexdigest(),
        "files": len(entries), "built": False,
        "note": "image build/push and node import are integration steps",
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    shutil.copyfile(Path(__file__).with_name("Dockerfile"), output / "Dockerfile")
    shutil.copyfile(Path(__file__).with_name("terraformrc"), output / "terraformrc")
    return manifest


def verify(directory):
    directory = Path(directory).resolve()
    manifest = json.loads((directory / "manifest.json").read_text())
    problems = []
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        value, name = line.split("  ", 1)
        path = directory / name
        if not path.is_file():
            problems.append("missing " + name)
        elif digest(path) != value:
            problems.append("checksum mismatch " + name)
    expected = {"bin/coder": manifest.get("coderSha256"), "bin/terraform": manifest.get("terraformSha256")}
    for name, value in expected.items():
        if not (directory / name).is_file() or digest(directory / name) != value:
            problems.append("manifest digest mismatch " + name)
    for name in ("Dockerfile", "terraformrc"):
        if not (directory / name).is_file():
            problems.append("missing " + name)
    return {"version": 1, "directory": str(directory), "ok": not problems, "problems": problems}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--coder")
    parser.add_argument("--terraform")
    parser.add_argument("--providers")
    parser.add_argument("--output")
    parser.add_argument("--image-ref", default="")
    parser.add_argument("--candidate", action="store_true", help="reject a customized Coder build")
    parser.add_argument("--verify")
    args = parser.parse_args()
    try:
        if args.verify:
            if any((args.coder, args.terraform, args.providers, args.output)):
                parser.error("--verify cannot be combined with build inputs")
            report = verify(args.verify)
        else:
            if not all((args.coder, args.terraform, args.providers, args.output)):
                parser.error("build requires --coder, --terraform, --providers and --output")
            report = build(args)
    except (ValueError, OSError) as error:
        print(json.dumps({"version": 1, "error": str(error)}, indent=2))
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
