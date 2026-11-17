-- R14: resize task generations and measured usage. Additive only.
ALTER TABLE storage_tasks
    ADD COLUMN IF NOT EXISTS operation text NOT NULL DEFAULT 'provision',
    ADD COLUMN IF NOT EXISTS previous_quota_bytes bigint,
    ADD COLUMN IF NOT EXISTS used_bytes bigint;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'storage_tasks_operation_check') THEN
        ALTER TABLE storage_tasks ADD CONSTRAINT storage_tasks_operation_check
            CHECK (operation IN ('provision','resize'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'storage_tasks_previous_positive') THEN
        ALTER TABLE storage_tasks ADD CONSTRAINT storage_tasks_previous_positive
            CHECK (previous_quota_bytes IS NULL OR previous_quota_bytes > 0);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'storage_tasks_used_nonnegative') THEN
        ALTER TABLE storage_tasks ADD CONSTRAINT storage_tasks_used_nonnegative
            CHECK (used_bytes IS NULL OR used_bytes >= 0);
    END IF;
END $$;
