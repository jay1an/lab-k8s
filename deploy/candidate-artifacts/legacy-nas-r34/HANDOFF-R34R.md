# R34R exact reservation release check (W2)

Product `5b70cee`, additive to R34Q.

- Before delete build, `observe_stopped` uses the existing read-only operator SQL helper
  (`trial_support.sql`) to query:
  - exact reservation id `f5dc9cbf-...` must exist once with
    `workspace_id=3aaf7f16-...`, `subject_id=ef9e04e7-...`, `state=RELEASED`;
  - owner has zero `RESERVED`/`COMMITTED` reservations.
- No result, row mismatch, read error, non-RELEASED target, or any active owner reservation
  blocks delete and retains account/volume. Summary `reserved.workspaces=0` is not accepted
  because committed reservations count as usage.
- Kubernetes pods/deployments/statefulsets/daemonsets checks and stop/resume behavior remain.
