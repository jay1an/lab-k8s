-- Independent observation history. No admission, hold, billing, or cleanup
-- decision reads these tables. There is deliberately no backfill from credits.
-- Serialize advancement with SELECT FOR UPDATE on a single bounded checkpoint.
CREATE TABLE IF NOT EXISTS gpu_history_cursor (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    checkpoint jsonb NOT NULL DEFAULT '{}'::jsonb
);
INSERT INTO gpu_history_cursor DEFAULT VALUES ON CONFLICT (singleton) DO NOTHING;

-- All counters are integral card-milliseconds. Weight in percent × card-ms
-- so that merging buckets never averages averages or turns a gap into 0%.
CREATE TABLE IF NOT EXISTS gpu_history_hours (
    hour_at timestamptz PRIMARY KEY,
    capacity_ms bigint NOT NULL CHECK (capacity_ms >= 0),
    measured_ms bigint NOT NULL CHECK (measured_ms BETWEEN 0 AND capacity_ms),
    weighted double precision NOT NULL CHECK (weighted BETWEEN 0 AND measured_ms * 100),
    known_ms bigint NOT NULL CHECK (known_ms BETWEEN 0 AND capacity_ms),
    assigned_ms bigint NOT NULL CHECK (assigned_ms BETWEEN 0 AND known_ms)
);

CREATE TABLE IF NOT EXISTS gpu_history_usage (
    hour_at timestamptz NOT NULL REFERENCES gpu_history_hours ON DELETE CASCADE,
    owner_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    source text NOT NULL CHECK (source IN ('workspace','training')),
    assigned_ms bigint NOT NULL CHECK (assigned_ms > 0),
    measured_ms bigint NOT NULL CHECK (measured_ms BETWEEN 0 AND assigned_ms),
    weighted double precision NOT NULL CHECK (weighted BETWEEN 0 AND measured_ms * 100),
    low_compute_ms bigint NOT NULL CHECK (low_compute_ms BETWEEN 0 AND measured_ms),
    peak_memory_bytes bigint CHECK (peak_memory_bytes >= 0),
    PRIMARY KEY (hour_at,owner_id,source)
);

-- Only qualified stretches are retained, one row per uninterrupted
-- allocation. execution is an opaque fingerprint, never a Pod or build ID.
CREATE TABLE IF NOT EXISTS gpu_history_quiet (
    execution text NOT NULL,
    started_at timestamptz NOT NULL,
    observed_until timestamptz NOT NULL CHECK (observed_until > started_at),
    owner_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    source text NOT NULL CHECK (source IN ('workspace','training')),
    node text NOT NULL,
    devices integer[] NOT NULL CHECK (cardinality(devices) BETWEEN 1 AND 64),
    peak_utilization double precision NOT NULL CHECK (peak_utilization BETWEEN 0 AND 100),
    peak_memory_bytes bigint NOT NULL CHECK (peak_memory_bytes >= 0),
    PRIMARY KEY (execution,started_at)
);
CREATE INDEX IF NOT EXISTS gpu_history_quiet_until ON gpu_history_quiet(observed_until DESC);
