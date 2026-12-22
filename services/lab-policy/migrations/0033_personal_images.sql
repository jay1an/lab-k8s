-- R57 personal images: mutable upload/progress state owned by W2; W3 owns
-- artifact content and returns authoritative status/digest/check results.
CREATE TABLE IF NOT EXISTS personal_images (
    id             uuid PRIMARY KEY,
    owner_id       uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    name           text NOT NULL,
    pool           text NOT NULL CHECK (pool IN ('cpu','gpu-standard')),
    source         text NOT NULL CHECK (source IN ('upload','registry')),
    reference      text NOT NULL DEFAULT '',
    size_bytes     bigint NOT NULL DEFAULT 0 CHECK (size_bytes >= 0),
    status         text NOT NULL CHECK (status IN ('uploading','checking','pending','preparing','ready','failed','rejected','revoked')),
    visibility     text NOT NULL DEFAULT 'private' CHECK (visibility IN ('private','public')),
    offset_bytes   bigint NOT NULL DEFAULT 0 CHECK (offset_bytes >= 0),
    chunk_hashes   jsonb NOT NULL DEFAULT '[]'::jsonb,
    digest         text NOT NULL DEFAULT '',
    reason         text NOT NULL DEFAULT '',
    jupyter        boolean NOT NULL DEFAULT false,
    environment    text NOT NULL DEFAULT '',
    allow_public   boolean NOT NULL DEFAULT false,
    image_ref      text NOT NULL DEFAULT '',
    checks         jsonb NOT NULL DEFAULT '[]'::jsonb,
    approved_by    uuid,
    approved_at    timestamptz,
    approved_digest text NOT NULL DEFAULT '',
    published_at   timestamptz,
    revoked_at     timestamptz,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now(),
    CHECK (source <> 'upload' OR size_bytes > 0),
    CHECK (source <> 'registry' OR length(reference) > 0)
);
CREATE INDEX IF NOT EXISTS personal_images_owner_idx ON personal_images(owner_id, created_at DESC);
CREATE INDEX IF NOT EXISTS personal_images_status_idx ON personal_images(status);

CREATE TABLE IF NOT EXISTS personal_image_jobs (
    image_id       uuid PRIMARY KEY REFERENCES personal_images(id) ON DELETE CASCADE,
    action         text NOT NULL CHECK (action IN ('probe','prepare')),
    digest         text NOT NULL,
    pool           text NOT NULL,
    nodes          jsonb NOT NULL DEFAULT '[]'::jsonb,
    lease_owner    text NOT NULL DEFAULT '',
    lease_id       uuid,
    lease_until    timestamptz,
    status         text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','leased','completed','failed','revoked')),
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
