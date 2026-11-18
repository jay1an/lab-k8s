ALTER TABLE environment_versions ADD COLUMN IF NOT EXISTS status_reason text NOT NULL DEFAULT '';
