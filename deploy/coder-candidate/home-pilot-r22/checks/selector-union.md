# R22F admission selector union (operator; render only)

## Live scopes that must be updated together

1. `ValidatingWebhookConfiguration/lab-runtime-workspace` — all **3** webhooks:
   `workspaces`, `binding`, `ephemeral`.
2. `ValidatingAdmissionPolicy/lab-runtime-static-pod` — `spec.matchConstraints.namespaceSelector`.
3. `ValidatingAdmissionPolicy/lab-runtime-static-workload` — same field.

Each selector currently has `matchLabels.lab.example/managed-by=lab-runtime` and an
`owner-id In [old-1,old-2]` expression. There is no selector on the VAPBindings; do not edit
bindings as a substitute.

## Render from the live snapshot

```sh
mkdir -p selector-snapshot
kubectl get validatingwebhookconfiguration lab-runtime-workspace -o yaml > selector-snapshot/webhook.yaml
kubectl get validatingadmissionpolicy lab-runtime-static-pod -o yaml > selector-snapshot/static-pod.yaml
kubectl get validatingadmissionpolicy lab-runtime-static-workload -o yaml > selector-snapshot/static-workload.yaml
python3 bin/render-selector-union.py --snapshot selector-snapshot \
  --old-owners 913005cc-de2e-4ecc-a987-8dd770bcaf98,ef9e04e7-5ecd-4248-8d0f-00eaf4a11286 \
  --new-owners <A>,<B> --out rendered-selectors
```

The renderer:

- refuses missing old owner, missing/extra webhook or VAP, non-In owner expression, wildcard,
  invalid/duplicate/old-equal new UUIDs;
- preserves CA, failurePolicy, rules, other labels/expressions and every non-selector field;
- emits three JSON patches and `rendered.yaml`; only the owner In list gains A/B.

Apply order in the approved window: three selector patches first, verify with the matrix,
then update Runtime `--pilot-owners` to the old+A/B union (Stage 2). Never remove old owners,
never use `matchLabels` owner alone, never an all-namespace selector, and never update only a
VAPBinding.

## Offline matrix (must be all-true / all-false)

`render-selector-union.py` evaluates 5 selectors (3 webhooks + 2 VAP) against:
old-1, old-2, A, B, other owner, no-owner, infrastructure namespace. It refuses unless:
old/A/B match all five and other/no-owner/infra match none. Record this matrix in the joint
acceptance sheet; actual cluster matching is rechecked in the live window.
