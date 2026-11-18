-- R15: environment catalog, immutable versions, image requests and GPU type catalog.
CREATE TABLE IF NOT EXISTS gpu_types (
    type_id          text PRIMARY KEY,
    vendor           text NOT NULL,
    product_name     text NOT NULL,
    memory_bytes     bigint NOT NULL CHECK (memory_bytes > 0),
    whole_card       boolean NOT NULL DEFAULT true,
    schedulable      boolean NOT NULL DEFAULT false,
    mixed_card_node  boolean NOT NULL DEFAULT false,
    capacity_known   boolean NOT NULL DEFAULT false,
    total            integer,
    available        integer,
    node_selector    jsonb NOT NULL DEFAULT '{}'::jsonb,
    updated_at       timestamptz NOT NULL DEFAULT now(),
    CHECK (total IS NULL OR total >= 0),
    CHECK (available IS NULL OR (available >= 0 AND (total IS NULL OR available <= total)))
);
INSERT INTO gpu_types (type_id, vendor, product_name, memory_bytes, whole_card, schedulable,
    mixed_card_node, capacity_known, total, available, node_selector)
VALUES ('tesla-t4-16gb', 'NVIDIA', 'Tesla T4', 17179869184, true, true, false, false, NULL, NULL,
        '{"lab.example/gpu-model":"Tesla-T4"}'::jsonb)
ON CONFLICT (type_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS environments (
    environment_id text PRIMARY KEY CHECK (environment_id ~ '^[a-z][a-z0-9-]{2,63}$'),
    name           text NOT NULL,
    series         text NOT NULL CHECK (series IN ('cpu-dev','cuda-dev','pytorch-gpu')),
    description    text NOT NULL DEFAULT '',
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS environment_versions (
    version_id      uuid PRIMARY KEY,
    environment_id  text NOT NULL REFERENCES environments (environment_id) ON DELETE CASCADE,
    version_label   text NOT NULL CHECK (version_label ~ '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$'),
    status          text NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft','testing','published','deprecated','revoked')),
    image_ref       text NOT NULL DEFAULT '',
    python_version  text NOT NULL DEFAULT '',
    cuda_version    text NOT NULL DEFAULT '',
    pytorch_version text NOT NULL DEFAULT '',
    ide_version     text NOT NULL DEFAULT '',
    agent_versions  jsonb NOT NULL DEFAULT '{}'::jsonb,
    build_evidence  text NOT NULL DEFAULT '',
    verification_evidence text NOT NULL DEFAULT '',
    coder_template_id uuid,
    coder_template_version_id uuid,
    published_at    timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (environment_id, version_label)
);
CREATE INDEX IF NOT EXISTS environment_versions_visible ON environment_versions (environment_id, status);

CREATE TABLE IF NOT EXISTS image_requests (
    request_id      uuid PRIMARY KEY,
    requester_id    uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    status          text NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','reviewing','approved','rejected','building','testing','available','failed','cancelled')),
    purpose         text NOT NULL,
    base_environment text NOT NULL,
    packages        jsonb NOT NULL DEFAULT '[]'::jsonb,
    gpu_required    boolean NOT NULL DEFAULT false,
    nvcc_required   boolean NOT NULL DEFAULT false,
    reference_urls  jsonb NOT NULL DEFAULT '[]'::jsonb,
    related_environment_id text,
    admin_reason    text NOT NULL DEFAULT '',
    delivered_environment_version_id uuid REFERENCES environment_versions (version_id),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS image_requests_owner ON image_requests (requester_id, created_at DESC);
