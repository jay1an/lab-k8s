CREATE TABLE IF NOT EXISTS home_backup_settings (
    owner_id uuid PRIMARY KEY REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    enabled boolean NOT NULL DEFAULT false,
    frequency text NOT NULL DEFAULT 'manual' CHECK (frequency IN ('manual','hourly','daily','weekly')),
    last_attempt_at timestamptz,
    last_success_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS home_backups (
    backup_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    status text NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','RUNNING','READY','FAILED')),
    trigger text NOT NULL DEFAULT 'manual',
    generation text NOT NULL DEFAULT '',
    consistency_mode text NOT NULL DEFAULT '',
    source_snapshot_at timestamptz,
    completed_at timestamptz,
    files bigint NOT NULL DEFAULT 0,
    bytes bigint NOT NULL DEFAULT 0,
    error_code text NOT NULL DEFAULT '',
    error_message text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS home_backups_active ON home_backups (owner_id)
    WHERE status IN ('PENDING','RUNNING');
