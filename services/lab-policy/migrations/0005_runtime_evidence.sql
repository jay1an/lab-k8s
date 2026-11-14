-- Round four: runtime evidence must identify the exact instance.
-- Additive; does not alter executed migrations.

ALTER TABLE reservations
    ADD COLUMN IF NOT EXISTS build_id uuid,
    ADD COLUMN IF NOT EXISTS spec_revision bigint NOT NULL DEFAULT 1;

ALTER TABLE observations
    ADD COLUMN IF NOT EXISTS build_id uuid,
    ADD COLUMN IF NOT EXISTS reservation_id uuid,
    ADD COLUMN IF NOT EXISTS spec_revision bigint NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS scan_id uuid,
    ADD COLUMN IF NOT EXISTS list_complete boolean NOT NULL DEFAULT false;

CREATE INDEX IF NOT EXISTS observations_latest
    ON observations (workspace_id, kind, name, observed_at DESC);

-- Release evidence is tied to one reservation and one scan.
CREATE INDEX IF NOT EXISTS observations_reservation
    ON observations (reservation_id, observed_at DESC);
