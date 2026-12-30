-- Retire account labels from training authorization. Preserve both original
-- view signatures. Refuse a migration which changes anyone's actual access.
CREATE TEMP TABLE previous_training_access ON COMMIT DROP AS
    SELECT owner_id, mode FROM student_training_permissions;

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
        (b.gpu_standard IN (1,2) AND b.gpu_standard::text=p.settings->>'gpus'
            AND COALESCE(p.settings->>'training','')='')
        OR (b.gpu_standard=0 AND p.settings->>'gpus'='0'
            AND p.settings->>'training' IN ('single','approval')))
    AND p.observed->'training'='true'::jsonb
    AND p.retirement='' AND s.username=p.username AND NOT s.is_admin
    AND NOT EXISTS(SELECT FROM platform_admins WHERE coder_user_id=p.owner_id);

DO $$
BEGIN
    IF EXISTS (
        (SELECT * FROM previous_training_access EXCEPT SELECT * FROM student_training_permissions)
        UNION ALL
        (SELECT * FROM student_training_permissions EXCEPT SELECT * FROM previous_training_access)
    ) THEN
        RAISE EXCEPTION 'review mismatched student training access before migration';
    END IF;
END $$;
