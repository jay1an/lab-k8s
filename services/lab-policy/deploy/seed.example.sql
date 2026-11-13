-- Seed the reviewed pool definitions and template mapping.
-- Run once per environment after the schema migration, with the real Coder
-- template UUIDs. Values are examples, not a policy the service hardcodes.
BEGIN;

INSERT INTO resource_pools (id, display_name, open, closed_reason, gpu_model,
    gpu_count_total, gpu_count_allocated, max_lease_seconds, requires_approval_for)
VALUES
  ('cpu', 'CPU Pool', true, '', 'none', NULL, NULL, 259200, '{}'),
  ('gpu-standard', 'Standard GPU Pool', true, '', 'Tesla T4', 4, 0, 86400, '{basic}'),
  ('gpu-premium', 'Premium GPU Pool', false, 'no premium hardware in the pilot', 'none', 0, 0, 43200, '{basic,gpu}')
ON CONFLICT (id) DO UPDATE SET
  display_name = EXCLUDED.display_name, open = EXCLUDED.open,
  closed_reason = EXCLUDED.closed_reason, gpu_model = EXCLUDED.gpu_model,
  gpu_count_total = EXCLUDED.gpu_count_total, max_lease_seconds = EXCLUDED.max_lease_seconds,
  requires_approval_for = EXCLUDED.requires_approval_for;

-- Replace the UUIDs with the active template versions imported by the operator.
INSERT INTO pool_templates (template_id, pool_id) VALUES
  ('00000000-0000-0000-0000-000000000001', 'cpu'),
  ('00000000-0000-0000-0000-000000000002', 'gpu-standard'),
  ('00000000-0000-0000-0000-000000000003', 'gpu-premium')
ON CONFLICT (template_id) DO UPDATE SET pool_id = EXCLUDED.pool_id;

COMMIT;
