-- The name is a label, never a join key. Preserve the original registration
-- payload for create retries. A pending value is a recovery point for a
-- lost Keycloak response, not a second visible identity.
SET LOCAL lock_timeout = '3s';
ALTER TABLE member_registrations
    ADD COLUMN IF NOT EXISTS initial_display_name text,
    ADD COLUMN IF NOT EXISTS name_revision integer NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS pending_display_name text,
    DROP CONSTRAINT IF EXISTS member_name_revision_valid,
    DROP CONSTRAINT IF EXISTS member_name_change_valid,
    ADD CONSTRAINT member_name_revision_valid CHECK
        ((initial_display_name IS NULL AND name_revision=1)
          OR (initial_display_name IS NOT NULL AND name_revision>1)),
    ADD CONSTRAINT member_name_change_valid CHECK
        (pending_display_name IS NULL OR (activated_at IS NOT NULL
             AND char_length(pending_display_name) BETWEEN 1 AND 64
             AND pending_display_name <> display_name));
