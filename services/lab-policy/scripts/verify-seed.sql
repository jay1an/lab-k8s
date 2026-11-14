INSERT INTO subjects (coder_user_id, username, tier, is_admin, status)
VALUES ('11111111-1111-4111-8111-111111111111','alice','basic',false,'active');
INSERT INTO subjects (coder_user_id, username, tier, is_admin, status)
VALUES ('99999999-9999-4999-8999-999999999999','ops','basic',false,'active');
INSERT INTO platform_admins (coder_user_id, source)
VALUES ('99999999-9999-4999-8999-999999999999','bootstrap');
INSERT INTO budgets (coder_user_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium)
VALUES ('99999999-9999-4999-8999-999999999999',8000,17179869184,0,0);
INSERT INTO homes (coder_user_id, status, hard_limit_bytes, uid, gid, project_id, volume_name)
VALUES ('11111111-1111-4111-8111-111111111111','READY',10737418240,10001,10001,42,'home-11111111111141118111111111111111');
INSERT INTO resource_pools (id, display_name) VALUES ('cpu','CPU Pool');
INSERT INTO pool_templates (template_id, pool_id)
VALUES ('22222222-2222-4222-8222-222222222222','cpu');
INSERT INTO reservations (id, subject_id, workspace_id, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes, state, build_intent_id, created_at, expires_at, build_id, spec_revision)
VALUES ('33333333-3333-4333-8333-333333333333','11111111-1111-4111-8111-111111111111','44444444-4444-4444-8444-444444444444','cpu',1000,1073741824,1,0,0,'COMMITTED','77777777-7777-4777-8777-777777777777','2026-11-14T00:00:00Z','2026-11-14T00:10:00Z','55555555-5555-4555-8555-555555555555',1);
INSERT INTO workspace_bindings (workspace_id, coder_user_id, template_id, template_version_id, namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, scratch_bytes, reservation_id, build_id, spec_revision)
VALUES ('44444444-4444-4444-8444-444444444444','11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222','66666666-6666-4666-8666-666666666666','coder-u-11111111-1111-4111-8111-111111111111','cpu',1000,1073741824,1,0,0,'33333333-3333-4333-8333-333333333333','55555555-5555-4555-8555-555555555555',1);
INSERT INTO ledger (coder_user_id, used_cpu, used_memory, used_gpu_standard, used_gpu_premium, used_workspaces, reserved_cpu, reserved_memory, reserved_gpu_standard, reserved_gpu_premium, revision)
VALUES ('11111111-1111-4111-8111-111111111111',0,0,0,0,1,0,0,1,0,7);
INSERT INTO idempotency_keys (key, method, path, body_hash, status)
VALUES ('seed-key','GET','/api/v2/lab/platform/x','seedhash',200);
INSERT INTO audit_events (id, action, actor_id, old_state)
VALUES ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','seed','11111111-1111-4111-8111-111111111111','{"seed":true}');
