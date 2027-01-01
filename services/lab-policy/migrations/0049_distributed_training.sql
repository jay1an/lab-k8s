-- One training record, one authorization and one aggregate reservation.
-- Controller-only receipts are separate from the public placement JSON.
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS pair_state jsonb
    CHECK (pair_state IS NULL OR jsonb_typeof(pair_state)='object');
ALTER TABLE gpu_credit_runs ADD COLUMN IF NOT EXISTS node_count smallint NOT NULL DEFAULT 1
    CHECK (node_count IN (1,2) AND cards % node_count=0);
ALTER TABLE gpu_credit_spans ADD COLUMN IF NOT EXISTS node_rank smallint NOT NULL DEFAULT 0
    CHECK (node_rank IN (0,1));

-- Include a host before the Pod exists. Inventory subtracts an unmatched
-- reservation on that host until it sees its exact, registered Pod UID.
CREATE OR REPLACE VIEW training_allocations AS
    SELECT t.id, t.owner_id, t.status, t.placement->>'gpu_type_id' AS gpu_type_id,
        r.node, r.pod_uid, r.node_rank, r.hosts,
        COALESCE((t.spec->>'gpu_count')::int,1) / r.hosts AS cards,
        (t.spec->>'cpu')::bigint / r.hosts AS cpu,
        (t.spec->>'memory_gib')::bigint / r.hosts AS memory_gib
    FROM training_jobs t
    CROSS JOIN LATERAL (
        SELECT t.placement->>'node', t.pod_uid, 0, CASE WHEN t.pair_state IS NULL THEN 1 ELSE 2 END
        UNION ALL
        SELECT t.placement->'peer'->>'node', (t.pair_state->>'pod_uid')::uuid, 1, 2
            WHERE t.pair_state IS NOT NULL
    ) AS r(node,pod_uid,node_rank,hosts)
    WHERE t.phase='train' AND t.finished_at IS NULL;
