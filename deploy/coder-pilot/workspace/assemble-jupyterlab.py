"""Add an offline Linux amd64 JupyterLab installation to a pinned OCI base."""

import argparse
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import shutil
import tarfile


def digest(stream):
    checksum = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        checksum.update(block)
    return "sha256:" + checksum.hexdigest()


def blob(output, data, media_type):
    checksum = digest(BytesIO(data))
    entry = tarfile.TarInfo("blobs/" + checksum.replace(":", "/"))
    entry.size = len(data)
    output.addfile(entry, BytesIO(data))
    return {"mediaType": media_type, "digest": checksum, "size": entry.size}


def document(value):
    return json.dumps(value, separators=(",", ":")).encode()


def normalise(member):
    member.uid = member.gid = member.mtime = 0
    member.uname = member.gname = "root"
    member.pax_headers = {}
    return member


def add_file(output, name, data):
    member = tarfile.TarInfo(name)
    member.size = len(data)
    output.addfile(member, BytesIO(data))


def create_layer(installed, layer_file):
    root = "opt/jupyterlab"
    with tarfile.open(layer_file, "w", format=tarfile.PAX_FORMAT) as layer:
        add_file(layer, root + "/pyvenv.cfg", b"home = /usr/bin\ninclude-system-site-packages = false\nversion = 3.13\n")
        for name in ("python", "python3", "python3.13"):
            member = tarfile.TarInfo(root + "/bin/" + name)
            member.type = tarfile.SYMTYPE
            member.linkname = "/usr/bin/python3"
            layer.addfile(member)
        for package in sorted(installed.iterdir()):
            if package.name in {"bin", ".lock", "__pycache__"}:
                continue
            if any(p.is_symlink() for p in package.rglob("*")) or package.is_symlink():
                raise ValueError("unexpected symlink in installed wheel files")
            destination = root if package.name in {"etc", "share"} else root + "/lib/python3.13/site-packages"
            layer.add(package, f"{destination}/{package.name}", filter=normalise)
    with layer_file.open("rb") as raw:
        diff_id = digest(raw)
    with layer_file.open("rb") as raw, layer_file.with_suffix(".tgz").open("wb") as destination:
        with gzip.GzipFile(fileobj=destination, filename="", mtime=0, compresslevel=5) as compressed:
            shutil.copyfileobj(raw, compressed)
    layer_file.unlink()
    return diff_id


def assemble(args):
    ref = "lab.local/workspace-jupyterlab"
    layer_file = args.output.with_suffix(".layer")
    diff_id = create_layer(args.installed, layer_file)
    compressed = layer_file.with_suffix(".tgz")
    try:
        with tarfile.open(args.base) as base, tarfile.open(args.output, "w") as output:
            def checked(descriptor):
                stream = base.extractfile("blobs/" + descriptor["digest"].replace(":", "/"))
                data = stream.read()
                if len(data) != descriptor["size"] or digest(BytesIO(data)) != descriptor["digest"]:
                    raise ValueError("base blob digest mismatch")
                return json.loads(data)

            [base_ref] = json.load(base.extractfile("index.json"))["manifests"]
            if base_ref["digest"] != args.base_digest:
                raise ValueError("base manifest does not match the approved digest")
            manifest = checked(base_ref)
            config = checked(manifest["config"])
            if (config["os"], config["architecture"], config["config"]["User"]) != ("linux", "amd64", "10000:10000"):
                raise ValueError("expected the approved non-root Linux amd64 workspace image")
            for descriptor in manifest["layers"]:
                name = "blobs/" + descriptor["digest"].replace(":", "/")
                member = base.getmember(name)
                if member.size != descriptor["size"] or digest(base.extractfile(member)) != descriptor["digest"]:
                    raise ValueError("base layer digest mismatch")
                output.addfile(member, base.extractfile(member))
            manifest["layers"].append(blob(output, compressed.read_bytes(), "application/vnd.oci.image.layer.v1.tar+gzip"))
            config["rootfs"]["diff_ids"].append(diff_id)
            config["history"].append({"created_by": "Install hash-locked Linux wheels for JupyterLab"})
            manifest["config"] = blob(output, document(config), "application/vnd.oci.image.config.v1+json")
            image = blob(output, document(manifest), "application/vnd.oci.image.manifest.v1+json")
            image["platform"] = {"os": "linux", "architecture": "amd64"}
            image["annotations"] = {"io.containerd.image.name": f"{ref}:jupyterlab-4.6.6",
                                    "org.opencontainers.image.ref.name": "jupyterlab-4.6.6"}
            add_file(output, "index.json", document({"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json", "manifests": [image]}))
            add_file(output, "oci-layout", b'{"imageLayoutVersion":"1.0.0"}')
            print(f"{ref}@{image['digest']}")
    finally:
        compressed.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--base-digest", required=True)
    parser.add_argument("--installed", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    assemble(parser.parse_args())
