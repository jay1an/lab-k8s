CREATE TABLE IF NOT EXISTS ssd_identities (
    backend_id text NOT NULL REFERENCES ssd_backends (backend_id),
    owner_id uuid NOT NULL REFERENCES subjects (coder_user_id),
    uid integer NOT NULL,
    gid integer NOT NULL,
    project_id integer NOT NULL,
    storage_path text NOT NULL,
    PRIMARY KEY (backend_id, owner_id),
    UNIQUE (backend_id, uid),
    UNIQUE (backend_id, project_id)
);
ALTER TABLE ssd_spaces ADD COLUMN IF NOT EXISTS storage_path text NOT NULL DEFAULT '';
