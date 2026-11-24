-- R15K: exact GPU type on requests/grants/reservations/bindings and catalog tier.
ALTER TABLE gpu_types ADD COLUMN IF NOT EXISTS tier text NOT NULL DEFAULT 'standard'
    CHECK (tier IN ('standard','premium'));
ALTER TABLE gpu_types ADD COLUMN IF NOT EXISTS nominal_memory_bytes bigint;
ALTER TABLE gpu_types ADD COLUMN IF NOT EXISTS visible_memory_bytes bigint;
UPDATE gpu_types SET nominal_memory_bytes=17179869184, visible_memory_bytes=16106127360,
    memory_bytes=16106127360 WHERE type_id='tesla-t4-16gb';
ALTER TABLE access_requests ADD COLUMN IF NOT EXISTS gpu_type_id text;
ALTER TABLE grants ADD COLUMN IF NOT EXISTS gpu_type_id text;
ALTER TABLE reservations ADD COLUMN IF NOT EXISTS gpu_type_id text;
ALTER TABLE workspace_bindings ADD COLUMN IF NOT EXISTS gpu_type_id text;

UPDATE access_requests SET gpu_type_id='' WHERE gpu_type_id IS NULL;
UPDATE grants SET gpu_type_id='' WHERE gpu_type_id IS NULL;
UPDATE reservations SET gpu_type_id='' WHERE gpu_type_id IS NULL;
UPDATE workspace_bindings SET gpu_type_id='' WHERE gpu_type_id IS NULL;
ALTER TABLE access_requests ALTER COLUMN gpu_type_id SET DEFAULT '', ALTER COLUMN gpu_type_id SET NOT NULL;
ALTER TABLE grants ALTER COLUMN gpu_type_id SET DEFAULT '', ALTER COLUMN gpu_type_id SET NOT NULL;
ALTER TABLE reservations ALTER COLUMN gpu_type_id SET DEFAULT '', ALTER COLUMN gpu_type_id SET NOT NULL;
ALTER TABLE workspace_bindings ALTER COLUMN gpu_type_id SET DEFAULT '', ALTER COLUMN gpu_type_id SET NOT NULL;
