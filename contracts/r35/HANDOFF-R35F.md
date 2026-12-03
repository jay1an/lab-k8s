# R35F evidence-based GPU allocation dedupe (W2)

Product `f8c3d35`, additive to R35E.

Resources snapshot may now include per-node trusted allocated Pod evidence:

```json
"gpu_pods": [{
  "node":"lab-t4-02", "pod_uid":"...", "namespace":"coder-u-...",
  "workspace_id":"...", "build_id":"...", "reservation_id":"...",
  "spec_revision":"1", "gpu_cards":1
}]
```

It is collected only from non-terminal Pods with GPU requests and the admission-owned
`lab-runtime` labels; the node comes from `spec.nodeName`.

Policy joins active COMMITTED reservations to `workspace_bindings` (owner/workspace/build/
spec_revision) and matches a snapshot Pod only when Pod UID, node, namespace, workspace,
build, reservation ID and revision are all exact. Only those matched cards are removed from
the node allocation external count. Unmatched committed cards are conservatively retained as
external as well as in the active-reservation deduction:

```text
external = max(allocated - matched_managed_cards, 0)
external = max(external, unmatched_committed_cards)
available = total - active_reservations - external
```

Consequences: matched managed running 1 -> 4-1=3; old committed missing evidence + external
1 -> 4-1-2=2 (conservative); RESERVED no Pod -> 3; released/stopped -> 4. Existing
reservations are never released. `/resources/snapshot` remains a node-aggregate view; no Pod
identities are exposed publicly.
