-- Lab policy schema, revision 1.
-- This database is owned by lab-policy. It never alters Coder's own tables;
-- only immutable Coder UUIDs are stored here.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version     integer PRIMARY KEY,
    applied_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS subjects (
    coder_user_id uuid PRIMARY KEY,
    username      text NOT NULL,
    display_name  text NOT NULL DEFAULT '',
    tier          text NOT NULL DEFAULT 'basic' CHECK (tier IN ('basic','gpu','advanced')),
    is_admin      boolean NOT NULL DEFAULT false,
    status        text NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS subjects_username_lower ON subjects (lower(username));

CREATE TABLE IF NOT EXISTS budgets (
    coder_user_id  uuid PRIMARY KEY REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    cpu_millicores bigint,
    memory_bytes   bigint,
    gpu_standard   integer,
    gpu_premium    integer,
    max_workspaces integer,
    scratch_bytes  bigint,
    home_bytes     bigint,
    updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS ledger (
    coder_user_id        uuid PRIMARY KEY REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    used_cpu             bigint NOT NULL DEFAULT 0,
    used_memory          bigint NOT NULL DEFAULT 0,
    used_gpu_standard    integer NOT NULL DEFAULT 0,
    used_gpu_premium     integer NOT NULL DEFAULT 0,
    used_workspaces      integer NOT NULL DEFAULT 0,
    used_scratch         bigint NOT NULL DEFAULT 0,
    reserved_cpu         bigint NOT NULL DEFAULT 0,
    reserved_memory      bigint NOT NULL DEFAULT 0,
    reserved_gpu_standard integer NOT NULL DEFAULT 0,
    reserved_gpu_premium integer NOT NULL DEFAULT 0,
    reserved_workspaces  integer NOT NULL DEFAULT 0,
    reserved_scratch     bigint NOT NULL DEFAULT 0,
    revision             bigint NOT NULL DEFAULT 1,
    updated_at           timestamptz NOT NULL DEFAULT now(),
    CHECK (used_cpu >= 0 AND used_memory >= 0 AND used_gpu_standard >= 0
           AND used_gpu_premium >= 0 AND used_workspaces >= 0 AND used_scratch >= 0),
    CHECK (reserved_cpu >= 0 AND reserved_memory >= 0 AND reserved_gpu_standard >= 0
           AND reserved_gpu_premium >= 0 AND reserved_workspaces >= 0 AND reserved_scratch >= 0)
);

CREATE TABLE IF NOT EXISTS resource_pools (
    id            text PRIMARY KEY CHECK (id IN ('cpu','gpu-standard','gpu-premium','system')),
    display_name  text NOT NULL,
    open          boolean NOT NULL DEFAULT true,
    closed_reason text NOT NULL DEFAULT '',
    gpu_model     text NOT NULL DEFAULT 'none',
    gpu_count_total integer,
    gpu_count_allocated integer,
    max_lease_seconds bigint NOT NULL DEFAULT 0,
    requires_approval_for text[] NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS pool_templates (
    template_id uuid PRIMARY KEY,
    pool_id     text NOT NULL REFERENCES resource_pools (id)
);

CREATE TABLE IF NOT EXISTS homes (
    coder_user_id    uuid PRIMARY KEY REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    status           text NOT NULL DEFAULT 'NOT_CONFIGURED'
                     CHECK (status IN ('NOT_CONFIGURED','PROVISIONING','READY','FAILED','SUSPENDED')),
    hard_limit_bytes bigint,
    used_bytes       bigint,
    enforce          text NOT NULL DEFAULT '',
    backend_kind     text NOT NULL DEFAULT '',
    volume_name      text NOT NULL DEFAULT '',
    uid              integer,
    gid              integer,
    project_id       integer,
    registered_at    timestamptz,
    last_error_code  text NOT NULL DEFAULT '',
    last_error_msg   text NOT NULL DEFAULT '',
    last_error_at    timestamptz,
    last_error_retryable boolean NOT NULL DEFAULT false,
    provision_task_id uuid,
    updated_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS access_requests (
    id               uuid PRIMARY KEY,
    subject_id       uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    status           text NOT NULL CHECK (status IN ('PENDING','APPROVED','REJECTED','CANCELLED','EXPIRED')),
    pool_id          text NOT NULL,
    cpu_millicores   bigint NOT NULL,
    memory_bytes     bigint NOT NULL,
    gpu_standard     integer NOT NULL,
    gpu_premium      integer NOT NULL,
    scratch_bytes    bigint NOT NULL DEFAULT 0,
    duration_seconds bigint NOT NULL,
    reason           text NOT NULL DEFAULT '',
    workspace_id     uuid,
    decision_actor   uuid,
    decision_reason  text NOT NULL DEFAULT '',
    decided_at       timestamptz,
    grant_id         uuid,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS access_requests_subject_idx ON access_requests (subject_id, created_at DESC);
CREATE INDEX IF NOT EXISTS access_requests_status_idx ON access_requests (status, created_at);
-- At most one pending application per subject and pool.
CREATE UNIQUE INDEX IF NOT EXISTS access_requests_one_pending
    ON access_requests (subject_id, pool_id) WHERE status = 'PENDING';

CREATE TABLE IF NOT EXISTS grants (
    id              uuid PRIMARY KEY,
    subject_id      uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    request_id      uuid NOT NULL REFERENCES access_requests (id) ON DELETE CASCADE,
    pool_id         text NOT NULL,
    max_cpu         bigint NOT NULL,
    max_memory      bigint NOT NULL,
    max_gpu_standard integer NOT NULL,
    max_gpu_premium integer NOT NULL,
    max_scratch     bigint NOT NULL DEFAULT 0,
    max_uses        integer NOT NULL,
    max_concurrent  integer NOT NULL,
    uses_consumed   integer NOT NULL DEFAULT 0,
    workspace_id    uuid,
    valid_from      timestamptz NOT NULL,
    valid_until     timestamptz NOT NULL,
    revoked_at      timestamptz,
    revoke_reason   text NOT NULL DEFAULT '',
    created_by      uuid NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (valid_until > valid_from),
    CHECK (max_uses > 0 AND max_concurrent > 0)
);
CREATE INDEX IF NOT EXISTS grants_subject_pool_idx ON grants (subject_id, pool_id, valid_until DESC);

CREATE TABLE IF NOT EXISTS reservations (
    id              uuid PRIMARY KEY,
    subject_id      uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    workspace_id    uuid NOT NULL,
    grant_id        uuid REFERENCES grants (id),
    pool_id         text NOT NULL,
    cpu_millicores  bigint NOT NULL,
    memory_bytes    bigint NOT NULL,
    gpu_standard    integer NOT NULL,
    gpu_premium     integer NOT NULL,
    scratch_bytes   bigint NOT NULL DEFAULT 0,
    state           text NOT NULL CHECK (state IN ('RESERVED','COMMITTED','RELEASED','EXPIRED')),
    adds_workspace  boolean NOT NULL DEFAULT false,
    build_intent_id uuid NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    committed_at    timestamptz,
    released_at     timestamptz,
    release_reason  text
);
CREATE UNIQUE INDEX IF NOT EXISTS reservations_intent ON reservations (build_intent_id);
CREATE INDEX IF NOT EXISTS reservations_state_idx ON reservations (state, expires_at);
CREATE INDEX IF NOT EXISTS reservations_grant_idx ON reservations (grant_id, state);
CREATE INDEX IF NOT EXISTS reservations_workspace_idx ON reservations (workspace_id, state);

CREATE TABLE IF NOT EXISTS workspace_bindings (
    workspace_id        uuid PRIMARY KEY,
    workspace_name      text NOT NULL DEFAULT '',
    coder_user_id       uuid NOT NULL REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    template_id         uuid NOT NULL,
    template_version_id uuid NOT NULL,
    namespace           text NOT NULL,
    pool_id             text NOT NULL,
    cpu_millicores      bigint NOT NULL,
    memory_bytes        bigint NOT NULL,
    gpu_standard        integer NOT NULL,
    gpu_premium         integer NOT NULL,
    scratch_bytes       bigint NOT NULL DEFAULT 0,
    reservation_id      uuid NOT NULL,
    build_id            uuid,
    registered_at       timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS workspace_bindings_namespace ON workspace_bindings (namespace);

CREATE TABLE IF NOT EXISTS usage_reports (
    workspace_id   uuid NOT NULL,
    coder_user_id  uuid NOT NULL,
    namespace      text NOT NULL,
    cpu_millicores bigint NOT NULL,
    memory_bytes   bigint NOT NULL,
    gpu_standard   integer NOT NULL,
    gpu_premium    integer NOT NULL,
    scratch_bytes  bigint NOT NULL DEFAULT 0,
    source         text NOT NULL,
    observed_at    timestamptz NOT NULL,
    PRIMARY KEY (workspace_id, source, observed_at)
);

CREATE TABLE IF NOT EXISTS audit_events (
    id             uuid PRIMARY KEY,
    action         text NOT NULL,
    actor_id       uuid NOT NULL,
    subject_id     uuid,
    resource_type  text NOT NULL DEFAULT '',
    resource_id    text NOT NULL DEFAULT '',
    decision       text NOT NULL DEFAULT '',
    reason         text NOT NULL DEFAULT '',
    old_state      jsonb,
    new_state      jsonb,
    correlation_id text NOT NULL DEFAULT '',
    source_ip      text NOT NULL DEFAULT '',
    workspace_id   uuid,
    grant_id       uuid,
    occurred_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS audit_occurred_idx ON audit_events (occurred_at DESC);
CREATE INDEX IF NOT EXISTS audit_subject_idx ON audit_events (subject_id, occurred_at DESC);
-- Audit is append only.
CREATE OR REPLACE RULE audit_no_update AS ON UPDATE TO audit_events DO INSTEAD NOTHING;
CREATE OR REPLACE RULE audit_no_delete AS ON DELETE TO audit_events DO INSTEAD NOTHING;

CREATE TABLE IF NOT EXISTS idempotency_keys (
    key         text PRIMARY KEY,
    method      text NOT NULL,
    path        text NOT NULL,
    body_hash   text NOT NULL,
    status      integer NOT NULL,
    response    jsonb,
    created_at  timestamptz NOT NULL DEFAULT now()
);
