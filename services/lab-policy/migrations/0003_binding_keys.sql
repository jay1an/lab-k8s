-- Round three: the binding table must key on (workspace_id, spec_revision).
-- The round-two table kept the old single-column primary key, so a second
-- revision or an idempotent replay hit workspace_bindings_pkey.

ALTER TABLE workspace_bindings DROP CONSTRAINT IF EXISTS workspace_bindings_pkey;
DROP INDEX IF EXISTS workspace_bindings_revision;

-- Existing rows are unique per workspace, so this cannot fail; if a future
-- deployment already has revisions, the pair is unique by construction.
ALTER TABLE workspace_bindings
    ADD CONSTRAINT workspace_bindings_pkey PRIMARY KEY (workspace_id, spec_revision);

-- A build may be replayed without creating a new revision.
CREATE UNIQUE INDEX IF NOT EXISTS workspace_bindings_build
    ON workspace_bindings (workspace_id, build_id) WHERE build_id IS NOT NULL;
