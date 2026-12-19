# Offline bootstrap image build

The bootstrap image is built offline from a trusted, already-present base image supplied by
the caller as `BASE_IMAGE=<repo>@sha256:<64 lowercase hex>`. `build_offline.sh` refuses tags and
invokes `docker build --pull=false`; the image entrypoint is `bootstrap_entry.py` and executes
the same `bootstrap.initialize` code used by tests. The Pod does not override `command`; its
eight fixed args are UID, GID, storage_id, claim, coder_uuid, pvc_uid, volume_handle,
generation. The test image digest `lab.local/lab-exchange-bootstrap@sha256:` + 64 `a` is
synthetic only and must not be deployed. Production must build/pin its own immutable digest.
