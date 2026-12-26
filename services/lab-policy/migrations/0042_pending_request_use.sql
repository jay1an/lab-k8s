-- A single-use training approval does not authorize a workspace. Even when
-- a shared grant might cover both, they require distinct pending decisions.
-- Keep every existing application, including its ID, state and audit links.
-- Migrate runs each file in a transaction. Install the new guard before
-- removing the stricter legacy index and fail on lock contention.
SET LOCAL lock_timeout = '3s';
CREATE UNIQUE INDEX access_requests_pending_by_use_next
    ON access_requests (subject_id, pool_id, (gpu_scope = 'training'))
    WHERE status = 'PENDING';
DROP INDEX access_requests_one_pending;
-- Preserve the index name for existing database tooling and upgrade replays.
ALTER INDEX access_requests_pending_by_use_next RENAME TO access_requests_one_pending;
