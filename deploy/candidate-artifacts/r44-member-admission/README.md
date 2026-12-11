# R44 first CPU member: minimal Runtime/admission increment

Input is a **read-only JSON List** exported from the live cluster. It must contain
exactly:

- one `Deployment/lab-runtime` in `lab-runtime-system`;
- one `ValidatingWebhookConfiguration` with exactly 3 webhooks;
- two `ValidatingAdmissionPolicy` objects;
- five `lab.example/owner-id` `In` namespace selectors, all carrying the same
  four existing UUIDs;
- one Runtime `--pilot-owners` argument with the same four UUIDs.

The renderer adds the W2 OIDC-verified new UUID to those five selectors and the
Runtime argument, preserving all other fields. It refuses drift, missing/extra
objects, duplicate owners and out-of-scope values.

## Preflight (read-only)

```sh
kubectl get deployment lab-runtime -n lab-runtime-system -o json > /tmp/r44-deployment.json
kubectl get validatingwebhookconfiguration -o json > /tmp/r44-webhooks.json
kubectl get validatingadmissionpolicy -o json > /tmp/r44-policies.json
python3 collect_live_bundle.py \
  --deployment /tmp/r44-deployment.json --webhooks /tmp/r44-webhooks.json \
  --policies /tmp/r44-policies.json --out /tmp/r44-baseline.json
python3 render_member_patches.py \
  --bundle /tmp/r44-baseline.json \
  --existing-owner O1 --existing-owner O2 --existing-owner O3 --existing-owner O4 \
  --new-owner NEW --out /tmp/r44-patches.json
python3 apply_patches.py --file /tmp/r44-patches.json --dry-run
# inspect every line; then the coordinator writes with:
python3 apply_patches.py --file /tmp/r44-patches.json --sync
```

`test_member_increment.py` uses four synthetic UUIDs and checks 4->5, all five
selectors, existing owners preserved, and drift/duplicate/out-of-scope rejection.

## Window order

1. Save `/tmp/r44-baseline.json` and its object UIDs; confirm current deployment
   ready and the four existing owners unchanged.
2. Apply the per-object JSON Patches in object order (admission objects first,
   Runtime last); each patch tests the object UID and original field value.
   `apply_patches.py` skips an object already carrying the new value. If one
   object was patched and another failed, rerun the same file: completed
   objects skip, the rest apply.
   Do not restart unrelated webhooks.
3. Verify Runtime ready, new member namespace `coder-u-<new>` becomes Ready,
   four existing owners still work, and CPU template `28edbfaf...` remains active
   with its normal permission/NAS/Home behavior. The first CPU member uses the
   default network policy; no R43 egress policy is applied here.
4. New member smoke: OIDC login, Coder UUID matches, workspace create/stop,
   namespace/PVC/Home and quota. Existing 12 old workspaces and other active
   workspaces remain untouched.

## Rollback / repeat

The rendered file is field-limited. If any step fails, use the generated
`rollback` entries, which test the object UID and the new field value, then
restore only these fields from the saved baseline. Do not `kubectl apply` a
whole live export over concurrent changes.

```sh
python3 apply_patches.py --file /tmp/r44-patches.json --direction rollback --sync
```

Verify the original four selectors and Runtime owners immediately after
rollback. Because the renderer refuses a bundle already containing the fifth
owner, do not reuse the patched bundle as a new base; restore the saved baseline
if a new render is required. There is no automatic retry of cluster writes.
