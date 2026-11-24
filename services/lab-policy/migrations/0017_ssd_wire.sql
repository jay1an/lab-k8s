ALTER TABLE ssd_backends ADD COLUMN IF NOT EXISTS nfs_server text NOT NULL DEFAULT '';
ALTER TABLE ssd_backends ADD COLUMN IF NOT EXISTS nfs_path text NOT NULL DEFAULT '';
ALTER TABLE ssd_tasks ADD COLUMN IF NOT EXISTS backup_generation bigint;
ALTER TABLE ssd_tasks ADD COLUMN IF NOT EXISTS consistency_mode text NOT NULL DEFAULT '';
