-- R50 pilot exchange bindings. Default-disabled in the API; each row is one
-- per-user Longhorn exchange volume. The six external fields are storage_id,
-- coder_uuid, nc_uid, posix_uid, enabled, generation; phase/pvc evidence is
-- server-side only and drives desired/constraints projections.
CREATE TABLE IF NOT EXISTS exchange_bindings (
    storage_id text PRIMARY KEY CHECK (storage_id ~ '^[0-9a-f]{32}$'),
    issuer text NOT NULL CHECK (length(issuer) > 0),
    subject text NOT NULL CHECK (length(subject) > 0),
    coder_user_id uuid NOT NULL UNIQUE REFERENCES subjects(coder_user_id),
    nc_uid text NOT NULL UNIQUE CHECK (nc_uid ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$'),
    posix_uid integer NOT NULL UNIQUE CHECK (posix_uid BETWEEN 1000 AND 2147483646),
    claim text NOT NULL UNIQUE CHECK (claim = ('exchange-' || storage_id)),
    namespace text NOT NULL,
    identity_active boolean NOT NULL,
    group_present boolean NOT NULL,
    manual_revoked boolean NOT NULL DEFAULT false,
    enabled boolean NOT NULL CHECK (enabled = (identity_active AND group_present AND NOT manual_revoked)),
    generation bigint NOT NULL CHECK (generation > 0),
    phase text NOT NULL CHECK (phase IN ('pending','ready','revoked')),
    capacity_bytes bigint NOT NULL CHECK (capacity_bytes = 10737418240),
    pvc_uid text NOT NULL DEFAULT '',
    volume_handle text NOT NULL DEFAULT '',
    revision bigint NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (issuer, subject),
    CHECK (namespace = ('coder-u-' || coder_user_id::text)),
    CHECK (phase <> 'pending' OR (pvc_uid = '' AND volume_handle = '')),
    CHECK (phase <> 'ready' OR (pvc_uid <> '' AND volume_handle <> ''))
);
CREATE INDEX IF NOT EXISTS exchange_bindings_phase_idx ON exchange_bindings(phase);
