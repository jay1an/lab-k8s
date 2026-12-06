ALTER TABLE environment_versions ADD COLUMN IF NOT EXISTS creation_options jsonb NOT NULL DEFAULT '[]'::jsonb;
