#!/usr/bin/env python3
"""Repair per-image OCI layouts: put manifest bytes under blobs and full ref annotations."""
import hashlib, json, os, pathlib, sys

ROOT = pathlib.Path(sys.argv[1])
REPO = {"longhorn-engine":"docker.io/longhornio/longhorn-engine","longhorn-manager":"docker.io/longhornio/longhorn-manager","longhorn-ui":"docker.io/longhornio/longhorn-ui","longhorn-instance-manager":"docker.io/longhornio/longhorn-instance-manager","longhorn-share-manager":"docker.io/longhornio/longhorn-share-manager","backing-image-manager":"docker.io/longhornio/backing-image-manager","support-bundle-kit":"docker.io/longhornio/support-bundle-kit","csi-attacher":"docker.io/longhornio/csi-attacher","csi-provisioner":"docker.io/longhornio/csi-provisioner","csi-node-driver-registrar":"docker.io/longhornio/csi-node-driver-registrar","csi-resizer":"docker.io/longhornio/csi-resizer","csi-snapshotter":"docker.io/longhornio/csi-snapshotter","livenessprobe":"docker.io/longhornio/livenessprobe"}

def main():
    fixed = 0
    for directory in sorted(p for p in ROOT.iterdir() if p.is_dir()):
        manifest_path = directory / "manifest.json"
        if not manifest_path.is_file():
            continue
        raw = manifest_path.read_bytes()
        digest = "sha256:" + hashlib.sha256(raw).hexdigest()
        blob = directory / "blobs" / "sha256" / digest.split(":",1)[1]
        blob.parent.mkdir(parents=True, exist_ok=True)
        blob.write_bytes(raw)
        doc = json.loads(raw)
        name = directory.name.rsplit("_",1)[0]
        tag = directory.name.rsplit("_",1)[1] if "_" in directory.name else "v1.13.0"
        repo = REPO.get(name, "docker.io/longhornio/" + name)
        index = {"schemaVersion": 2, "manifests": [{
            "mediaType": doc.get("mediaType", "application/vnd.docker.distribution.manifest.v2+json"),
            "digest": digest, "size": len(raw),
            "annotations": {"org.opencontainers.image.ref.name": repo + ":" + tag}}]}
        (directory / "index.json").write_text(json.dumps(index, indent=1) + "\n")
        (directory / "oci-layout").write_text('{"imageLayoutVersion":"1.0.0"}\n')
        fixed += 1
    print("fixed", fixed)
    return 0

if __name__ == "__main__":
    sys.exit(main())
