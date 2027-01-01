-- CPU-resolved checkpoint receipt. The client request stays immutable in
-- spec and the existing contract continues to cover code and dependencies.
-- A resumed job cannot acquire GPUs without a successful CPU receipt.
-- Format 0 predates the project index. Its built-in examples saved only
-- final weights and had no resume argument. Older user scripts can still
-- be used if their original code and dependency contract is reproduced.
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS snapshot_version smallint NOT NULL DEFAULT 0;
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS resume_checkpoint jsonb;
ALTER TABLE training_jobs DROP CONSTRAINT IF EXISTS training_resume_receipt;
ALTER TABLE training_jobs ADD CONSTRAINT training_resume_receipt CHECK (
    (resume_checkpoint IS NULL OR
        (jsonb_typeof(resume_checkpoint)='object' AND spec ? 'resume'
         AND resume_checkpoint ?& ARRAY['path','bytes','sha256']))
    AND (NOT (spec ? 'resume') OR
        (contract ~ '^[a-f0-9]{64}$' AND
         ((phase <> 'train' AND status <> 'queued') OR resume_checkpoint IS NOT NULL)))
);
