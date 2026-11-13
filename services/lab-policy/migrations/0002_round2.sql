-- Round two: ADR-002 naming, multiple workspaces per user, spec revisions,
-- platform administrators, namespace status, observations and storage tasks.
-- Additive and idempotent; no Coder table is touched.

-- 1. A user may hold several workspaces, so the namespace is no longer unique.
DROP INDEX IF EXISTS workspace_bindings_namespace;

-- 2. Bindings become versioned by build instead of one row per workspace.
ALTER TABLE workspace_bindings
    ADD COLUMN IF NOT EXISTS spec_revision bigint NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS owner_label text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS home_claim text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS build_intent text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS superseded_at timestamptz;

CREATE UNIQUE INDEX IF NOT EXISTS workspace_bindings_revision
    ON workspace_bindings (workspace_id, spec_revision);

-- 3. Platform administrators are a Lab-side decision, not the Coder owner role.
CREATE TABLE IF NOT EXISTS platform_admins (
    coder_user_id uuid PRIMARY KEY REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    granted_by    uuid NOT NULL DEFAULT '00000000-0000-0000-0000-000000000000',
    source        text NOT NULL DEFAULT 'bootstrap',
    created_at    timestamptz NOT NULL DEFAULT now()
);

-- 4. W3 namespace projection status.
CREATE TABLE IF NOT EXISTS namespace_status (
    coder_user_id uuid PRIMARY KEY REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    namespace     text NOT NULL,
    ready         boolean NOT NULL DEFAULT false,
    suspended     boolean NOT NULL DEFAULT false,
    applied       integer NOT NULL DEFAULT 0,
    revision      bigint NOT NULL DEFAULT 0,
    message       text NOT NULL DEFAULT '',
    reported_at   timestamptz NOT NULL DEFAULT now()
);

-- 5. Observed objects. Latest row per (workspace, kind, name) wins.
CREATE TABLE IF NOT EXISTS observations (
    workspace_id  uuid NOT NULL,
    coder_user_id uuid NOT NULL,
    namespace     text NOT NULL,
    kind          text NOT NULL,
    name          text NOT NULL DEFAULT '',
    object_uid    text NOT NULL DEFAULT '',
    state         text NOT NULL,
    pending_since timestamptz,
    cpu_millicores bigint NOT NULL DEFAULT 0,
    memory_bytes  bigint NOT NULL DEFAULT 0,
    gpu_standard  integer NOT NULL DEFAULT 0,
    gpu_premium   integer NOT NULL DEFAULT 0,
    source        text NOT NULL DEFAULT 'kubernetes',
    observed_at   timestamptz NOT NULL,
    PRIMARY KEY (workspace_id, kind, name)
);
CREATE INDEX IF NOT EXISTS observations_user_idx ON observations (coder_user_id, observed_at DESC);

-- 6. Home provisioning task queue with leases.
CREATE TABLE IF NOT EXISTS storage_tasks (
    task_id       uuid PRIMARY KEY,
    coder_user_id uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    namespace     text NOT NULL,
    quota_bytes   bigint NOT NULL,
    status        text NOT NULL DEFAULT 'PENDING'
                  CHECK (status IN ('PENDING','LEASED','READY','FAILED')),
    attempt       integer NOT NULL DEFAULT 0,
    lease_until   timestamptz,
    error_code    text NOT NULL DEFAULT '',
    error_message text NOT NULL DEFAULT '',
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
-- One open task per user.
CREATE UNIQUE INDEX IF NOT EXISTS storage_tasks_open
    ON storage_tasks (coder_user_id) WHERE status IN ('PENDING','LEASED');

-- 7. A monotonic revision for desired-state snapshots.
CREATE TABLE IF NOT EXISTS desired_revision (
    id       integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    revision bigint NOT NULL DEFAULT 1
);
INSERT INTO desired_revision (id, revision) VALUES (1, 1) ON CONFLICT DO NOTHING;
