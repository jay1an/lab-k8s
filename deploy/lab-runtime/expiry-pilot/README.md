# Isolated expiry pilot deployment

Runs **only** `--mode=expiry`: no shared controller, no admission webhook, no
leader election, one replica. The app still mounts a dedicated Coder write token
and a pilot Policy runtime token from Secrets; none are committed.

## Workload inputs

| Input | Meaning |
| --- | --- |
| `--owner` | exactly one test owner UUID |
| `--workspace` | exactly one test workspace UUID |
| `--build` | current start build UUID |
| `--namespace` | optional; must equal `coder-u-<owner>` |
| `--image` | the built lab-runtime image digest |
| `--policy-url` | pilot/isolated Policy internal URL |
| `--coder-url` | Coder base URL for stop writes |

The renderer refuses a missing/empty/invalid owner, workspace or build, a
mismatched namespace, or a wrong-shaped UUID. Runtime's Processor also refuses
to start with any scope dimension empty (owner/workspace/build intersection).

The rendered `pilot.yaml` contains:

- one Namespace (`lab-runtime-expiry-pilot`), one Recreate Deployment, replicas 1;
- one ServiceAccount;
- a namespace `Role`/`RoleBinding` for `get/list/watch pods` in **only**
  `coder-u-<owner>`; no cluster-wide RBAC, no workload writes;
- Secret references `lab-runtime-expiry-coder-token` and
  `lab-runtime-expiry-policy-token`;
- args with all three scopes and `--expiry-stop-enabled=true`.

## Render / check

```sh
python3 render.py \
  --owner 0a985f29-705f-46bb-bf6d-caf0e8915d62 \
  --workspace bed3deb4-e618-4b2b-86f4-5e4022e4d9aa \
  --build c5d3dd9d-6b23-4e34-b070-8754545f4fad \
  --namespace coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62 \
  --image lab.local/lab-runtime@sha256:REPLACE \
  --policy-url http://pilot-policy.internal:8100 \
  --coder-url https://coder.example.invalid \
  --out rendered

python3 test_render.py
kubectl apply --dry-run=server -f rendered/pilot.yaml
```

## Secrets (operator only)

Create dedicated values outside Git; never reuse the read-only collector token:

```sh
kubectl create secret generic lab-runtime-expiry-coder-token \
  -n lab-runtime-expiry-pilot --from-literal=token="$CODER_EXPIRY_WRITE_TOKEN"
kubectl create secret generic lab-runtime-expiry-policy-token \
  -n lab-runtime-expiry-pilot --from-literal=token="$PILOT_POLICY_RUNTIME_TOKEN"
```

The Coder token must be allowed to stop only the test owner's workspace (Coder
RBAC/ownership), and the Policy token must be the pilot runtime credential whose
candidate/verify endpoints are bound to the test owner. If a shared Policy is
used, the read boundary is the pilot DB/credential, not this processor: the
processor still fetches the whole snapshot, then filters by owner/workspace/build
before any verifier or Coder call. A separate pilot Policy database is preferred.

## Apply / stop / revoke

```sh
kubectl apply -f rendered/pilot.yaml
kubectl -n lab-runtime-expiry-pilot rollout status deploy/lab-runtime-expiry-pilot
# emergency stop: no new stop calls
kubectl -n lab-runtime-expiry-pilot scale deploy/lab-runtime-expiry-pilot --replicas=0
# remove the pilot entirely (does NOT delete the test workspace/Home)
kubectl delete -f rendered/pilot.yaml --ignore-not-found
kubectl delete secret -n lab-runtime-expiry-pilot lab-runtime-expiry-coder-token lab-runtime-expiry-policy-token --ignore-not-found
```

Deleting the pilot does not delete the target workspace or personal disk. It
only stops the expiry loop. The existing shared Runtime remains read-only.

## Isolation boundary

- A mixed-in candidate with another owner, workspace or current build is marked
  `skipped` before verifier/Coder; expected Coder GET/POST count is zero.
- The Pod observer Role is namespace-scoped to the test namespace.
- The deployment must not be scaled to >1 replica; it has no leader election by
  design, and duplicate stop writers are avoided by Recreate/replicas 1.
- If the current build changes, update `--expiry-builds`/rerender; old build
  candidates are stale and never stopped.

## W2 pilot credential binding

The W2 pilot contract (`contracts/r41-pilot/policy-pilot.yaml`) provides a
runtime credential Secret (for example `lab-policy-pilot-runtime`) whose
candidate and verify endpoints are owner-scoped. W3 does not copy the token.
Render with its actual URL and Secret name; copy/ExternalSecret the Secret into
`lab-runtime-expiry-pilot` (Kubernetes Secrets cannot be mounted across
namespaces):

```sh
python3 render.py ... \
  --policy-url https://policy-pilot.example.invalid \
  --policy-secret lab-policy-pilot-runtime \
  --coder-secret lab-coder-expiry-write \
  --credential-owner "$TEST_OWNER" \
  --owner "$TEST_OWNER" --workspace "$TEST_WORKSPACE" --build "$CURRENT_BUILD" \
  --image "$LAB_RUNTIME_IMAGE" --coder-url https://coder.example.invalid --out rendered
```

The renderer refuses `--credential-owner` != owner, missing owner/workspace/build,
invalid UUIDs and wrong namespace. `pilot-metadata.json` records owner,
workspace, current build, credential owner and both Secret references for the
joint authorization record.

The Coder write credential is issued for the dedicated test account with
`user:read,template:read,workspace:read,workspace:update,workspace:stop`, short
lifetime. A foreign workspace stop is expected 404; the W3 scope prevents the
processor from attempting it at all. If either Secret is absent/invalid the Pod
fails closed (no successful stop/release); there is no fallback to the shared
read-only token. Revocation: scale to 0, delete pilot objects and both Secrets;
the workspace and Home remain.
