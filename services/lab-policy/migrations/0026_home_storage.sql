CREATE TABLE IF NOT EXISTS home_storage_locations (
    owner_id uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    volume_name text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('longhorn','nfs')),
    nodes jsonb NOT NULL,
    observed_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_id, volume_name)
);
CREATE TABLE IF NOT EXISTS home_usage_observations (
    owner_id uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    volume_name text NOT NULL,
    backend_kind text NOT NULL CHECK (backend_kind IN ('longhorn','nfs')),
    used_bytes bigint NOT NULL CHECK (used_bytes >= 0),
    source text NOT NULL,
    observed_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_id, volume_name)
);
