ALTER TABLE gpu_types ADD COLUMN IF NOT EXISTS node_selectors_verified boolean NOT NULL DEFAULT false;
UPDATE gpu_types SET node_selectors_verified=true WHERE type_id LIKE 'test-%';
