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
