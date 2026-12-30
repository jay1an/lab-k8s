-- A selection is a reference to one immutable revision. Archiving closes it
-- for new selections, never for a registration already accepted by the IdP.
CREATE TABLE IF NOT EXISTS resource_template_versions (
    template_id uuid NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 48 AND btrim(name)=name),
    cores integer NOT NULL CHECK (cores BETWEEN 1 AND 1024),
    memory_gib integer NOT NULL CHECK (memory_gib BETWEEN 1 AND 16384),
    workspaces integer NOT NULL CHECK (workspaces BETWEEN 1 AND 100),
    home_gib integer NOT NULL CHECK (home_gib BETWEEN 1 AND 65536),
    gpus integer NOT NULL CHECK (gpus BETWEEN 0 AND 2),
    training text NOT NULL CHECK (training='' OR (training IN ('single','approval') AND gpus=0)),
    monthly_credits integer NOT NULL CHECK (monthly_credits BETWEEN 0 AND 1000000),
    created_by uuid NOT NULL REFERENCES subjects(coder_user_id),
    created_at timestamptz NOT NULL DEFAULT now(),
    retired_at timestamptz,
    PRIMARY KEY(template_id,revision)
);
CREATE UNIQUE INDEX IF NOT EXISTS resource_template_active
    ON resource_template_versions(template_id) WHERE retired_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS resource_template_name
    ON resource_template_versions(lower(name)) WHERE retired_at IS NULL;

-- Simulation only. A zero allowance deliberately has no scheduling effect.
ALTER TABLE budgets ADD COLUMN IF NOT EXISTS gpu_monthly_credits integer NOT NULL DEFAULT 60
    CHECK (gpu_monthly_credits BETWEEN 0 AND 1000000);

ALTER TABLE member_registrations
    ADD COLUMN IF NOT EXISTS template_id uuid,
    ADD COLUMN IF NOT EXISTS template_revision bigint,
    DROP CONSTRAINT IF EXISTS member_registrations_profile_check,
    DROP CONSTRAINT IF EXISTS registration_template_version;
ALTER TABLE member_registrations
    ADD CONSTRAINT member_registrations_profile_check CHECK (
        profile IN ('none','starter','research','custom') AND (profile='custom')=(template_id IS NOT NULL)
    ),
    ADD CONSTRAINT registration_template_version FOREIGN KEY(template_id,template_revision)
        REFERENCES resource_template_versions(template_id,revision) MATCH FULL;
ALTER TABLE student_enrollments
    ADD COLUMN IF NOT EXISTS template_id uuid,
    ADD COLUMN IF NOT EXISTS template_revision bigint,
    DROP CONSTRAINT IF EXISTS student_enrollments_profile_check,
    DROP CONSTRAINT IF EXISTS enrollment_template_version;
ALTER TABLE student_enrollments
    ADD CONSTRAINT student_enrollments_profile_check CHECK (
        profile IN ('starter','research','custom') AND (profile='custom')=(template_id IS NOT NULL)
    ),
    ADD CONSTRAINT enrollment_template_version FOREIGN KEY(template_id,template_revision)
        REFERENCES resource_template_versions(template_id,revision) MATCH FULL;
