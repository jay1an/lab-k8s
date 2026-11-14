-- W1 round 4: lease identity and normalized receipts for the home task queue.
ALTER TABLE storage_tasks ADD COLUMN IF NOT EXISTS lease_id uuid;
ALTER TABLE storage_tasks ADD COLUMN IF NOT EXISTS worker_id text NOT NULL DEFAULT '';
ALTER TABLE storage_tasks ADD COLUMN IF NOT EXISTS receipt jsonb;

CREATE INDEX IF NOT EXISTS storage_tasks_claimable
    ON storage_tasks (created_at)
    WHERE status IN ('PENDING', 'LEASED');
