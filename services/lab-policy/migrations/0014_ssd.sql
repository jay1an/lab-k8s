CREATE TABLE IF NOT EXISTS ssd_spaces (
    space_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL UNIQUE REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'NOT_CONFIGURED'
        CHECK (status IN ('NOT_CONFIGURED','PENDING','PROVISIONING','READY','FAILED','SUSPENDED','UNAVAILABLE')),
    source_node text NOT NULL DEFAULT '',
    namespace text NOT NULL DEFAULT '',
    uid integer, gid integer, project_id integer,
    desired_bytes bigint CHECK (desired_bytes IS NULL OR desired_bytes > 0),
    effective_bytes bigint CHECK (effective_bytes IS NULL OR effective_bytes > 0),
    used_bytes bigint CHECK (used_bytes IS NULL OR used_bytes >= 0),
    last_error_code text NOT NULL DEFAULT '',
    last_error_message text NOT NULL DEFAULT '',
    last_error_retryable boolean NOT NULL DEFAULT false,
    revision bigint NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS ssd_tasks (
    task_id uuid PRIMARY KEY,
    space_id uuid NOT NULL REFERENCES ssd_spaces (space_id) ON DELETE CASCADE,
    owner_id uuid NOT NULL,
    operation text NOT NULL CHECK (operation IN ('provision','resize','sync')),
    status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','LEASED','READY','FAILED','CANCELLED')),
    desired_bytes bigint,
    lease_id uuid, worker_id text NOT NULL DEFAULT '', attempt integer NOT NULL DEFAULT 0,
    lease_until timestamptz,
    trigger text NOT NULL DEFAULT 'manual' CHECK (trigger IN ('manual','scheduled')),
    source_snapshot_at timestamptz, completed_at timestamptz,
    error_code text NOT NULL DEFAULT '', error_message text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS ssd_tasks_active ON ssd_tasks (space_id, operation)
    WHERE status IN ('PENDING','LEASED');
CREATE TABLE IF NOT EXISTS ssd_sync_settings (
    owner_id uuid PRIMARY KEY REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    enabled boolean NOT NULL DEFAULT false,
    frequency text NOT NULL DEFAULT 'manual' CHECK (frequency IN ('manual','hourly','daily','weekly')),
    last_attempt_at timestamptz, last_success_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now()
);
