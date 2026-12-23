-- The public spec contains only relative paths. Keep the approved storage
-- identity separately so revocation never retargets a queued job, and so a
-- retiring Job can still be matched against its original volume.
ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS exchange_ref jsonb;
