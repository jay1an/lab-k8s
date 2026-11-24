CREATE TABLE IF NOT EXISTS ssd_backends (
    backend_id text PRIMARY KEY,
    node text NOT NULL,
    mountpoint text NOT NULL,
    storage_root text NOT NULL,
    filesystem_uuid uuid NOT NULL,
    uid integer NOT NULL,
    gid integer NOT NULL,
    project_id integer NOT NULL,
    inode_limit bigint NOT NULL DEFAULT 0,
    backup_profile_id text NOT NULL DEFAULT '',
    capacity_bytes bigint NOT NULL CHECK (capacity_bytes >= 0),
    committed_bytes bigint NOT NULL DEFAULT 0 CHECK (committed_bytes >= 0),
    verified boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (committed_bytes <= capacity_bytes)
);
ALTER TABLE ssd_spaces ADD COLUMN IF NOT EXISTS backend_id text REFERENCES ssd_backends (backend_id);
ALTER TABLE ssd_spaces ADD COLUMN IF NOT EXISTS backend_ready boolean NOT NULL DEFAULT false;
ALTER TABLE ssd_spaces ADD COLUMN IF NOT EXISTS binding_ready boolean NOT NULL DEFAULT false;
ALTER TABLE ssd_spaces ADD COLUMN IF NOT EXISTS claim text NOT NULL DEFAULT '';
ALTER TABLE ssd_spaces ADD COLUMN IF NOT EXISTS pv_name text NOT NULL DEFAULT '';
