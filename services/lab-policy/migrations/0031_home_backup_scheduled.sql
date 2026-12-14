CREATE TABLE IF NOT EXISTS home_backup_scheduled (
    owner_id uuid PRIMARY KEY REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    run_id text NOT NULL DEFAULT '',
    job_name text NOT NULL,
    pvc_uid text NOT NULL,
    volume text NOT NULL,
    state text NOT NULL CHECK (state IN ('success','failed','no_new_data','unknown')),
    reason_code text NOT NULL,
    observed_at timestamptz NOT NULL,
    completed_at timestamptz,
    backup_uid text NOT NULL DEFAULT '',
    backup_name text NOT NULL DEFAULT '',
    last_success_at timestamptz,
    updated_at timestamptz NOT NULL
);
