-- One row per student managed by the account service. No account details
-- leave PostgreSQL. A receipt from a previous revision is valid in flight.
WITH plans AS (
    SELECT p.*, s.status AS owner_status, h.status AS home_status,
           coalesce((p.settings->>'exchange')::boolean, false) AS wants_exchange,
           coalesce((p.settings->>'projects')::boolean, false) AS wants_projects,
           coalesce((p.settings->>'gpus')::int, 0) AS cards,
           coalesce(p.settings->>'training', '') <> '' AS training_only,
           (r.activated_at IS NOT NULL AND r.academic_role='student'
             AND r.idp_id=p.idp_id AND r.username=p.username
             AND r.coder_user_id IS NOT DISTINCT FROM p.owner_id
             AND (p.owner_id IS NULL OR (s.username=p.username AND NOT s.is_admin
                  AND NOT EXISTS (SELECT FROM platform_admins a WHERE a.coder_user_id=p.owner_id)))) AS linked,
           b.gpu_standard, b.gpu_premium,
           t.owner_id IS NOT NULL AS can_train,
           h.status='READY' AND h.initialized AS has_home,
           e.enabled IS TRUE AND e.phase='ready' AS has_exchange,
           e.coder_user_id IS NULL OR (NOT e.enabled AND e.phase='revoked') AS revoked,
           e.identity_active IS TRUE AS exchange_identity,
           v.student_id IS NOT NULL AS has_view,
           v.owner_id=p.owner_id AND v.volume_name=h.volume_name AND v.posix_uid=h.uid AS view_matches
      FROM student_services p
      LEFT JOIN member_registrations r ON r.request_id=p.id
      LEFT JOIN subjects s ON s.coder_user_id=p.owner_id
      LEFT JOIN budgets b ON b.coder_user_id=p.owner_id
      LEFT JOIN homes h ON h.coder_user_id=p.owner_id
      LEFT JOIN active_student_training t ON t.owner_id=p.owner_id
      LEFT JOIN exchange_bindings e ON e.coder_user_id=p.owner_id
      LEFT JOIN student_project_views v ON v.student_id=p.id
), health AS MATERIALIZED (
    -- Classify each record once across all counters. The old registration
    -- path (initial_access={}) never promised a managed student record.
    SELECT 'inconsistent' AS result
      FROM member_registrations r
     WHERE r.activated_at IS NOT NULL AND r.academic_role='student'
       AND r.initial_access <> '{}'::jsonb
       AND NOT EXISTS (SELECT FROM student_services p WHERE p.id=r.request_id)
    UNION ALL
    SELECT CASE
        WHEN linked IS NOT TRUE THEN 'inconsistent'
        -- Keep files and immutable volume receipts. Revoke access, not storage.
        WHEN stage='graduated' OR retirement='graduated' THEN CASE
            WHEN stage='graduated' AND retirement='graduated'
             AND (owner_id IS NULL OR (owner_status='suspended' AND gpu_standard=0 AND gpu_premium=0))
             AND NOT has_view AND revoked AND NOT exchange_identity AND NOT can_train
             AND NOT EXISTS (SELECT FROM grants g WHERE g.subject_id=p.owner_id
                             AND g.revoked_at IS NULL AND g.valid_until>now())
             AND NOT EXISTS (SELECT FROM access_requests a WHERE a.subject_id=p.owner_id
                             AND a.status='PENDING')
             THEN 'graduated' ELSE 'not_closed' END
        WHEN stage='ready' AND owner_status='suspended' THEN 'paused'
        WHEN stage='ready' THEN CASE
            WHEN retirement='' AND (owner_id IS NULL OR (owner_status='active' AND gpu_standard=cards AND coalesce(gpu_premium,0)=0))
             AND (NOT (wants_projects OR wants_exchange OR cards>0 OR training_only) OR has_home)
             AND (cards>0 OR training_only)=can_train
             AND can_train=coalesce((observed->>'training')::boolean, false)
             AND wants_projects=coalesce((observed->>'projects')::boolean, false)
             AND wants_exchange=coalesce((observed->>'exchange')::boolean, false)
             AND coalesce(settings->'advisors', '[]')=coalesce(observed->'advisors', '[]')
             AND CASE WHEN wants_exchange THEN has_exchange ELSE revoked END
             AND CASE WHEN wants_projects AND NOT wants_exchange THEN has_view AND view_matches
                      ELSE NOT has_view END
             THEN 'ready' ELSE 'inconsistent' END
        WHEN stage='blocked' THEN 'blocked'
        -- ClaimStudent deliberately skips unlinked portal accounts.
        WHEN stage='portal' AND owner_id IS NULL THEN 'waiting'
        WHEN next_check < now() - interval '15 minutes'
             AND (leased_until IS NULL OR leased_until<=now()) THEN 'overdue'
        WHEN stage='retry' THEN 'retry'
        WHEN stage IN ('cloud','teacher') THEN 'waiting'
        WHEN stage='disk' AND home_status='FAILED' THEN 'disk_failed'
        ELSE 'working'
    END AS result
    FROM plans p
)
SELECT json_build_object(
    'total', count(*),
    'ready', count(*) FILTER (WHERE result='ready'),
    'paused', count(*) FILTER (WHERE result='paused'),
    'graduated', count(*) FILTER (WHERE result='graduated'),
    'working', count(*) FILTER (WHERE result='working'),
    'waiting', count(*) FILTER (WHERE result='waiting'),
    'retry', count(*) FILTER (WHERE result='retry'),
    'blocked', count(*) FILTER (WHERE result='blocked'),
    'overdue', count(*) FILTER (WHERE result='overdue'),
    'disk_failed', count(*) FILTER (WHERE result='disk_failed'),
    'not_closed', count(*) FILTER (WHERE result='not_closed'),
    'inconsistent', count(*) FILTER (WHERE result='inconsistent')
) FROM health;
