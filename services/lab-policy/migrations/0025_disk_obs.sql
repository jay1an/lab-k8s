CREATE TABLE IF NOT EXISTS home_disk_observations (
    owner_id uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    volume_name text NOT NULL,
    total_bytes bigint NOT NULL CHECK (total_bytes > 0),
    used_bytes bigint NOT NULL CHECK (used_bytes >= 0),
    available_bytes bigint NOT NULL CHECK (available_bytes >= 0),
    observed_at timestamptz NOT NULL,
    source text NOT NULL DEFAULT 'coder_agent',
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_id, volume_name),
    CHECK (used_bytes + available_bytes <= total_bytes)
);
