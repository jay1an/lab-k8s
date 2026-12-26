-- Only an explicitly selected mode enables training for a zero-workspace-GPU
-- student. Never adopt an earlier account or skip the namespace setup receipt.
CREATE OR REPLACE VIEW student_training_permissions AS
    SELECT p.owner_id, COALESCE(p.settings->>'training','') AS mode
    FROM student_services p
    JOIN member_registrations r ON r.request_id=p.id AND r.coder_user_id=p.owner_id
        AND r.activated_at IS NOT NULL AND r.academic_role='student' AND r.idp_id=p.idp_id
    JOIN student_enrollments e ON e.owner_id=p.owner_id
    JOIN subjects s ON s.coder_user_id=p.owner_id
    JOIN budgets b ON b.coder_user_id=p.owner_id
    JOIN homes h ON h.coder_user_id=p.owner_id AND h.status='READY' AND h.initialized
    WHERE s.status='active' AND (
        (s.tier IN ('gpu','advanced') AND b.gpu_standard>0 AND p.settings->>'gpus' IN ('1','2')
            AND COALESCE(p.settings->>'training','')='')
        OR (s.tier='basic' AND b.gpu_standard=0 AND p.settings->>'gpus'='0'
            AND p.settings->>'training' IN ('single','approval')))
    AND p.observed->'training'='true'::jsonb
    AND p.retirement='' AND s.username=p.username AND NOT s.is_admin
    AND NOT EXISTS(SELECT FROM platform_admins WHERE coder_user_id=p.owner_id);

-- Keep the single-column signature consumed by older releases.
CREATE OR REPLACE VIEW active_student_training AS
    SELECT owner_id FROM student_training_permissions;

-- A training approval has one consumption, a start window and a separate run
-- budget. Existing grants retain their absolute valid_until and zero run budget.
ALTER TABLE grants ADD COLUMN IF NOT EXISTS run_seconds integer NOT NULL DEFAULT 0;
ALTER TABLE grants ADD COLUMN IF NOT EXISTS dispatched_at timestamptz;
ALTER TABLE grants DROP CONSTRAINT IF EXISTS training_grant_shape;
ALTER TABLE grants ADD CONSTRAINT training_grant_shape CHECK (
    (gpu_scope <> 'training' AND run_seconds=0 AND dispatched_at IS NULL)
    OR (gpu_scope='training' AND max_uses=1 AND max_concurrent=1
        AND uses_consumed BETWEEN 0 AND 1 AND workspace_id IS NULL
        AND (uses_consumed=1) = (dispatched_at IS NOT NULL)
        AND (dispatched_at IS NULL OR (dispatched_at>=valid_from AND dispatched_at<valid_until))
        AND max_gpu_standard+max_gpu_premium BETWEEN 1 AND 8
        AND run_seconds BETWEEN 60 AND 86400));

-- Support the read-time IN_USE grant view without duplicating job state.
CREATE INDEX IF NOT EXISTS active_runs_by_grant ON training_jobs(grant_id)
    WHERE grant_id IS NOT NULL AND phase='train' AND status IN ('starting','running');
