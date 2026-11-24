ALTER TABLE ssd_tasks ADD COLUMN IF NOT EXISTS files bigint NOT NULL DEFAULT 0;
ALTER TABLE ssd_tasks ADD COLUMN IF NOT EXISTS bytes bigint NOT NULL DEFAULT 0;

ALTER TABLE ssd_tasks ALTER COLUMN backup_generation TYPE text USING backup_generation::text;
