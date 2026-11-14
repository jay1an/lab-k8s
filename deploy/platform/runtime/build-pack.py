#!/usr/bin/env python3
"""Assemble and verify an immutable linux/amd64 candidate runtime pack.

Candidate packs require the pinned official Coder SHA-256; a non-ELF input, a
small stub, a hash mismatch or a +lab customized build is refused. The pack
contains coder, terraform, lab-policy-helper, the provider mirror, a
candidate terraformrc and the image Dockerfile, plus full file hashes.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[3]
TERRAFORMRC = """# Install providers only from the mounted candidate pack.
provider_installation {
  filesystem_mirror {
    path    = "/opt/lab/runtime/providers"
    include = ["registry.terraform.io/*/*"]
  }
  direct {
    exclude = ["registry.terraform.io/*/*"]
  }
}
"""


def hash_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def elf_amd64(path, name):
    data = Path(path).read_bytes()[:20] if Path(path).stat().st_size >= 20 else b""
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        raise ValueError("%s is not a 64-bit little-endian ELF" % name)
    if int.from_bytes(data[18:20], "little") != 62:
        raise ValueError("%s is not x86-64" % name)


def all_files(directory):
    return sorted(path for path in Path(directory).rglob("*") if path.is_file())


def build(args):
    output = Path(args.output).resolve()
    if output.exists():
        raise ValueError("output already exists; packs are immutable")
    if output == ROOT or ROOT in output.parents:
        raise ValueError("output must not be inside the source checkout")
    for name, value in (("coder", args.coder), ("terraform", args.terraform), ("helper", args.helper)):
        elf_amd64(value, "bin/" + name)
    if args.candidate:
        if not args.official_coder_sha256:
            raise ValueError("candidate builds require --official-coder-sha256")
        if Path(args.coder).stat().st_size < 1 << 20:
            raise ValueError("official Coder binary is implausibly small")
        if hash_file(args.coder) != args.official_coder_sha256:
            raise ValueError("Coder SHA-256 does not match the pinned official artifact")
        with open(args.coder, "rb") as stream:
            if b"+lab." in stream.read(8 << 20):
                raise ValueError("candidate packs must use the official Coder binary")
    if not Path(args.providers).is_dir():
        raise ValueError("providers must be an existing directory")
    provider_files = [path for path in all_files(args.providers) if path.is_file()]
    required = [item.strip() for item in args.require_providers.split(",") if item.strip()]
    for name in required:
        if not any(path.name.startswith("terraform-provider-" + name) or
                   ("/" + name + "/") in str(path) for path in provider_files):
            raise ValueError("providers are missing the %s provider" % name)

    output.mkdir(parents=True, mode=0o700)
    (output / "bin").mkdir(mode=0o755)
    for name, source in (("coder", args.coder), ("terraform", args.terraform),
                        ("lab-policy-helper", args.helper)):
        shutil.copyfile(source, output / "bin" / name)
        os.chmod(output / "bin" / name, 0o755)
    shutil.copytree(args.providers, output / "providers", symlinks=False)
    for path in all_files(output / "providers"):
        # Archives stay 0644; only the provider ELF must be executable.
        executable = path.suffix != ".zip" and path.read_bytes()[:4] == b"\x7fELF"
        os.chmod(path, 0o755 if executable else 0o644)
    (output / "terraformrc").write_text(TERRAFORMRC)
    os.chmod(output / "terraformrc", 0o644)
    shutil.copyfile(Path(__file__).with_name("Dockerfile"), output / "Dockerfile")
    os.chmod(output / "Dockerfile", 0o644)

    entries = {str(path.relative_to(output)): hash_file(path) for path in all_files(output)}
    (output / "SHA256SUMS").write_text(
        "\n".join("%s  %s" % (value, name) for name, value in sorted(entries.items())) + "\n")
    manifest = {
        "version": 2, "platform": "linux/amd64", "sourceRef": args.source_ref,
        "imageRef": args.image_ref, "built": False, "candidate": bool(args.candidate),
        "officialCoderSha256": hash_file(args.coder) if args.candidate else None,
        "files": entries,
        "providers": sorted({path.name.split("_")[0] for path in all_files(output / "providers")
                             if path.name.startswith("terraform-provider-")}),
        "note": "image build/import and digest recording are integration steps",
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    return manifest


def verify(directory):
    directory = Path(directory).resolve()
    problems = []
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest.get("version") != 2:
        problems.append("unsupported manifest version")
    for name in ("bin/coder", "bin/terraform", "bin/lab-policy-helper"):
        path = directory / name
        if not path.is_file() or path.is_symlink():
            problems.append("missing " + name)
        elif not os.access(path, os.X_OK):
            problems.append("not executable " + name)
    if (directory / "terraformrc").read_text() != TERRAFORMRC:
        problems.append("terraformrc differs from the candidate contract")
    expected = manifest.get("files", {})
    actual = {str(path.relative_to(directory)) for path in all_files(directory)
              if path.name not in ("SHA256SUMS", "manifest.json")}
    if set(expected) - actual:
        problems.append("missing files: " + ",".join(sorted(set(expected) - actual)))
    if actual - set(expected):
        problems.append("unregistered files: " + ",".join(sorted(actual - set(expected))))
    for name, value in expected.items():
        path = directory / name
        if path.name in ("SHA256SUMS", "manifest.json"):
            continue
        if not path.is_file() or hash_file(path) != value:
            problems.append("checksum mismatch " + name)
    for path in (directory / "providers").rglob("*"):
        if not path.is_file() or path.suffix == ".zip":
            continue
        if path.name.startswith("terraform-provider-") or path.read_bytes()[:4] == b"\x7fELF":
            if not os.access(path, os.X_OK):
                problems.append("provider ELF is not executable: " + str(path.relative_to(directory)))
    dockerfile = (directory / "Dockerfile").read_text()
    for needle in ("COPY bin/coder /usr/local/share/lab-runtime/bin/coder",
                   "COPY bin/lab-policy-helper /usr/local/share/lab-runtime/bin/lab-policy-helper"):
        if needle not in dockerfile:
            problems.append("Dockerfile lacks " + needle)
    return {"version": 2, "ok": not problems, "problems": problems}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coder")
    parser.add_argument("--terraform")
    parser.add_argument("--helper")
    parser.add_argument("--providers")
    parser.add_argument("--output")
    parser.add_argument("--image-ref", default="")
    parser.add_argument("--source-ref", default="")
    parser.add_argument("--official-coder-sha256")
    parser.add_argument("--candidate", action="store_true")
    parser.add_argument("--require-providers", default="coder,kubernetes,external")
    parser.add_argument("--verify")
    args = parser.parse_args()
    try:
        if args.verify:
            report = verify(args.verify)
        else:
            if not all((args.coder, args.terraform, args.helper, args.providers, args.output, args.source_ref)):
                parser.error("build requires --coder --terraform --helper --providers --output --source-ref")
            report = build(args)
    except (ValueError, OSError) as error:
        print(json.dumps({"version": 2, "error": str(error)}))
        return 1
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0 if report.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
