# Private OCI registry plan (joint)

Single OCI Distribution instance on the control node; backend `/data/lab-image-registry`
(separate from Home/registry, Retain PV). Future NAS migration follows the registry
storage contract; NAS is not a Kubernetes node.

- TLS: `lab-image-registry-auth` Secret holds `tls.crt`/`tls.key` and `htpasswd`;
  nodes must trust the serving CA before pulls. No plaintext registry.
- Write access: build/admin credentials only; nodes get a read-only credential.
- Versions are immutable; GC: list tags/digests, verify no workspace/template
  references, then `registry garbage-collect` in a maintenance window; keep at
  least two rollback revisions (not just "latest two").
- Rollback: re-point template version to the previous digest; running Pods are not
  changed by a push, and Home data/venv are never rolled back by image rollback.
- Apply/build/import/digest pinning are joint steps; this round did not deploy.

## Not implemented yet

The manifest has a single htpasswd Secret. Actual admin-write vs node-read-only
separation (reverse proxy policy or token scopes) is **not implemented**; do not
treat the current htpasswd as role-based access control. TLS Secret, CA trust,
digest pinning, deployment and node import remain joint steps.
