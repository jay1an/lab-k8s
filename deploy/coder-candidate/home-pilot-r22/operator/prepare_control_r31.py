#!/usr/bin/env python3
"""Build the accepted R31 control images locally from cached bases; never deploy."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[4]
ACCEPTED = "c7608b54083355224d88ea1ce55d753dcd06d33c"
GO = Path("/home/jay1an/coder/tools/go/bin/go")
NODE = Path("/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin")
STORE = Path("/home/jay1an/coder/development/target/joint-build-r10-v1/rootless-store")


def run(argv, cwd, env, log):
    with log.open("a") as stream:
        subprocess.run([str(x) for x in argv], cwd=cwd, env=env, stdout=stream,
                       stderr=subprocess.STDOUT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=ROOT / "target/prepare-control-r31q")
    args = parser.parse_args()
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    product = ["services/lab-policy", "services/lab-runtime", "web/lab-portal", "deploy/lab-portal-candidate"]
    subprocess.run(["git", "diff", "--exit-code", ACCEPTED, "--", *product], cwd=ROOT, check=True)
    if subprocess.check_output(["git", "status", "--porcelain", "--", *product], cwd=ROOT, text=True).strip():
        raise ValueError("commit the accepted product before building")
    bundle = args.bundle.resolve()
    bundle.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name in ("contexts", "images", "tools", "checks", "evidence", "build-runroot"):
        (bundle / name).mkdir(mode=0o700)
    (bundle / "SOURCE_REF").write_text(source + "\n")
    (bundle / "ACCEPTED_REF").write_text(ACCEPTED + "\n")
    env = {**os.environ, "PATH": str(NODE) + os.pathsep + os.environ.get("PATH", ""),
           "GOTOOLCHAIN": "local", "GOPROXY": "off", "CGO_ENABLED": "0",
           "GOOS": "linux", "GOARCH": "amd64"}
    for name in ("lab-policy", "lab-runtime"):
        context = bundle / "contexts" / name
        context.mkdir()
        run([GO, "build", "-trimpath", "-o", context / name, "./cmd/" + name],
            ROOT / "services" / name, env, bundle / "evidence" / (name + "-compile.log"))
        (context / "Containerfile").write_text(
            f"FROM localhost/{name}:r10-v1\nCOPY {name} /usr/local/bin/{name}\n"
            f'USER 65532:65532\nENTRYPOINT ["/usr/local/bin/{name}"]\nCMD []\n'
            f'LABEL org.opencontainers.image.revision="{source}"\n')
        print("compiled " + name, flush=True)
    portal_env = {**env, "VITE_PORTAL_ENV": "production", "VITE_ALLOW_FIXTURE": "false",
                  "VITE_CODER_ACCESS_URL": "https://coder-candidate.lab.internal",
                  "VITE_CODER_APP_HOSTNAME": "*.apps.coder-candidate.lab.internal",
                  "VITE_IDP_RUNTIME_CONFIG": "true",
                  "VITE_IDP_TRUSTED_ISSUER": "https://idp-candidate.lab.internal/realms/lab-candidate",
                  "PORTAL_SOURCE_REF": source}
    run([NODE / "npm", "run", "build"], ROOT / "web/lab-portal", portal_env,
        bundle / "evidence/portal-production.log")
    metadata = json.loads((ROOT / "web/lab-portal/dist/build-metadata.json").read_text())
    if (metadata["source_ref"] != source or metadata["environment"] != "production"
            or metadata["fixture_allowed"] or metadata["dirty"] or not metadata["source_verified"]):
        raise ValueError("unexpected Portal production build")
    context = bundle / "contexts/lab-portal"
    context.mkdir()
    shutil.copytree(ROOT / "web/lab-portal/dist", context / "html")
    shutil.copy2(ROOT / "deploy/lab-portal-candidate/nginx.conf", context / "nginx.conf")
    (context / "Containerfile").write_text(
        "FROM localhost/lab-portal:r10-v1\nUSER 0\nRUN rm -rf /usr/share/nginx/html/*\n"
        "COPY html/ /usr/share/nginx/html/\nCOPY nginx.conf /etc/nginx/nginx.conf\nUSER 101:101\nEXPOSE 8080\n"
        'CMD ["nginx","-p","/usr/share/nginx/","-g","daemon off;","-c","/etc/nginx/nginx.conf"]\n'
        f'LABEL org.opencontainers.image.revision="{source}"\n')
    print("built production Portal", flush=True)
    buildah = ["buildah", "--storage-driver", "vfs", "--root", str(STORE),
               "--runroot", str(bundle / "build-runroot")]
    rows = []
    for name in ("lab-policy", "lab-runtime", "lab-portal"):
        context = bundle / "contexts" / name
        tag = "localhost/" + name + ":r31q"
        log = bundle / "evidence" / (name + "-image.log")
        # This host's chroot builder only supports host networking. Cached-only
        # bases and COPY/rm instructions perform no network downloads.
        run([*buildah, "bud", "--isolation", "chroot", "--network", "host", "--pull=never",
             "--format", "oci", "--layers=false", "-t", tag, "-f", context / "Containerfile", context], ROOT, env, log)
        archive = bundle / "images" / (name + ".oci.tar")
        run([*buildah, "push", "--format", "oci", tag, "oci-archive:" + str(archive)], ROOT, env, log)
        with tarfile.open(archive) as tf:
            index = json.load(tf.extractfile("index.json"))
        if len(index["manifests"]) != 1:
            raise ValueError("expected one linux/amd64 image")
        digest = index["manifests"][0]["digest"]
        rows.append({"name": name, "image": "localhost/" + name + "@" + digest,
                     "manifest_digest": digest, "source_ref": source, "bytes": archive.stat().st_size})
        print("packaged " + name, flush=True)
    (bundle / "images.json").write_text(json.dumps(rows, indent=2) + "\n")
    shutil.copy2(Path(__file__).with_name("control_import_r31.py"), bundle / "tools/host_import.py")
    print(json.dumps({"built": True, "images": len(rows), "source_ref": source,
                      "bundle": str(bundle), "deployed": False}), flush=True)


if __name__ == "__main__":
    main()
