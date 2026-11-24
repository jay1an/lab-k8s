ALTER TABLE workspace_bindings ADD COLUMN IF NOT EXISTS gpu_node_selector jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE workspace_bindings ADD COLUMN IF NOT EXISTS gpu_visible_memory_bytes bigint;
ALTER TABLE workspace_bindings ADD COLUMN IF NOT EXISTS gpu_nominal_memory_bytes bigint;
ALTER TABLE workspace_bindings ADD COLUMN IF NOT EXISTS gpu_whole_card boolean NOT NULL DEFAULT false;
ALTER TABLE workspace_bindings ADD COLUMN IF NOT EXISTS gpu_mixed_card_node boolean NOT NULL DEFAULT false;
