"""Extract the checked Linux executables from the pinned upstream OCI layout."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import tarfile


MEMBERS = {"opt/coder": "coder", "usr/local/bin/terraform": "terraform"}


def sha256(path):
    with path.open("rb") as stream:
        checksum = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def checked_blob(layout, digest, size=None):
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("Expected a SHA-256 descriptor")
    reference = digest.split(":")[1]
    blob = layout / "blobs" / "sha256" / reference
    if (size is not None and blob.stat().st_size != size) or sha256(blob) != reference:
        raise ValueError(f"Digest verification failed for {digest}")
    return blob


def extract(layout, manifest_digest, output):
    manifest = json.loads(checked_blob(layout, manifest_digest).read_text())
    config = manifest["config"]
    image = json.loads(checked_blob(layout, config["digest"], config["size"]).read_text())
    if image["os"] != "linux" or image["architecture"] != "amd64":
        raise ValueError("Expected the Linux amd64 image")
    found = set()
    for descriptor in manifest["layers"]:
        blob = checked_blob(layout, descriptor["digest"], descriptor["size"])
        with tarfile.open(blob, "r|*") as layer:
            for member in layer:
                name = MEMBERS.get(member.name.removeprefix("./"))
                if name is None:
                    continue
                if not member.isfile() or name in found:
                    raise ValueError(f"Unexpected image entry for {name}")
                target = output / name
                with layer.extractfile(member) as source, target.open("xb") as destination:
                    shutil.copyfileobj(source, destination)
                with target.open("rb") as executable:
                    header = executable.read(20)
                if header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\x3e\x00":
                    raise ValueError(f"{name} is not a Linux amd64 executable")
                target.chmod(0o700)
                found.add(name)
    if found != set(MEMBERS.values()):
        raise ValueError("The OCI image does not contain both expected executables")
    (output / "SHA256SUMS").write_text("".join(f"{sha256(output / name)}  {name}\n" for name in sorted(found)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layout", type=Path)
    parser.add_argument("digest")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    args.output.mkdir(mode=0o700)
    extract(args.layout, args.digest, args.output)
    print("Checked Coder and Terraform executables.")


if __name__ == "__main__":
    main()
