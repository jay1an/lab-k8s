# R34M r8-member retirement operator (W2)

Target: Coder `ef9e04e7-5ecd-4248-8d0f-00eaf4a11286`, username `r8-member`, UID/GID 10001,
workspace `3aaf7f16-e95f-4e45-a454-40a120aa249f`, reservation
`f5dc9cbf-62f8-4012-8922-cfadc99098e0`. r8-admin/r22a/r22b are out of scope.

## Prepare (default: no writes)

```bash
python3 member_retirement.py plan  --snapshot /private/member-retirement-snapshot.json
python3 member_retirement.py check --snapshot /private/member-retirement-snapshot.json
```

The snapshot is read-only facts collected by W3/coordinator: exact Coder user, exactly one
workspace, no admin roles, Policy uid/gid and reservation, exact Keycloak id/username/email.
`plan` refuses wrong UUID/username, extra/missing workspaces, admin target. It reports blockers
and `ready_for_execute:false` until the workspace is stopped and the trusted observation has
released the reservation.

## Execute (coordinator only, not this worker)

```bash
export R34_OPERATOR_ACK=DELETE-R8-MEMBER
# Protected env/secret refs only; no argv credentials:
#   LAB_IDP_INTERNAL_URL=http://keycloak.lab-idp-candidate.svc:8080
#   LAB_IDP_ADMIN_USER / LAB_IDP_ADMIN_PASSWORD (or LAB_IDP_ADMIN_FROM_STDIN=1)
#   LAB_CODER_PUBLIC_URL=https://...  LAB_POLICY_ADMIN_URL/TOKEN
python3 member_retirement.py execute \
  --snapshot /private/member-retirement-snapshot.json \
  --bundle /private/r34-retirement-bundle \
  --ca /path/docs/coordination/executed/A1/candidate-ca.crt \
  --checkpoint /private/r34-member-retirement-state.json
```

Order/checkpoint: phase 1 Policy/Coder suspend + state; phase 2 owner maintenance session
(`trial_support.maintenance`, always logout/wait) stops then deletes exactly that workspace;
phase 3 exact Keycloak realm `lab-candidate` account delete. A failure returns nonzero and
leaves the checkpoint; completed checkpoint refuses repeat. Coder public HTTPS uses the
explicit candidate CA; no unverified TLS. Realm/client and other accounts are never deleted.
Keycloak UID/email must match the snapshot; the Coder UUID is not used as a Keycloak UUID.

This tool does not touch NFS/PVs/paths, does not raw-SQL delete Policy history, and leaves a
suspended/audit tombstone. It is prepared/tested offline only; worker did not execute it.
