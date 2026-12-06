ALTER TABLE access_requests ADD COLUMN IF NOT EXISTS gpu_scope text NOT NULL DEFAULT '';
ALTER TABLE grants ADD COLUMN IF NOT EXISTS gpu_scope text NOT NULL DEFAULT '';
UPDATE access_requests SET gpu_scope = CASE
    WHEN gpu_type_id <> '' THEN 'type'
    WHEN gpu_standard + gpu_premium > 0 THEN 'untyped'
    ELSE '' END
WHERE gpu_scope = '';
UPDATE grants SET gpu_scope = CASE
    WHEN gpu_type_id <> '' THEN 'type'
    WHEN max_gpu_standard + max_gpu_premium > 0 THEN 'untyped'
    ELSE '' END
WHERE gpu_scope = '';
