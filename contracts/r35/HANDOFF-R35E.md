# R35E managed GPU allocation dedupe (W2)

Product `13e8f8b`.

`RefreshGPUFromSnapshot` previously treated the entire Kubernetes node `allocated.gpu_cards`
as external while `refreshGPUType` also subtracted active Policy reservations, so one managed
running T4 was counted twice (4 -> 2 instead of 3).

Now, before subtracting external allocation, Policy subtracts committed managed cards once:

```sql
SELECT r.gpu_type_id, SUM(r.gpu_standard+r.gpu_premium)
FROM reservations r
JOIN workspace_bindings b
  ON b.workspace_id=r.workspace_id AND b.coder_user_id=r.subject_id
 AND b.build_id=r.build_id AND b.spec_revision=r.spec_revision
WHERE r.state='COMMITTED' AND r.build_id IS NOT NULL
GROUP BY r.gpu_type_id
```

`external = max(sum(node.allocated.gpu_cards) - committed_managed_cards, 0)`; the existing
`total - active_reservations - external` still subtracts RESERVED/COMMITTED once. RESERVED
(no Pod) is not subtracted from external and continues to occupy capacity. External workloads
remain independent. Existing reservations are never released by refresh.

Expected arithmetic: 4 total, 1 managed COMMITTED included in allocated=1 -> available 3;
plus 1 external allocated=2 -> 2; stop/release + allocated=0 -> 4; RESERVED without Pod and
allocated=0 -> 3.
