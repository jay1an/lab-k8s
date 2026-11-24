ALTER TABLE gpu_types ADD COLUMN IF NOT EXISTS observed_at timestamptz;
ALTER TABLE gpu_types ADD COLUMN IF NOT EXISTS snapshot_revision bigint NOT NULL DEFAULT 0;
ALTER TABLE gpu_types ADD COLUMN IF NOT EXISTS external_occupied integer NOT NULL DEFAULT 0;
