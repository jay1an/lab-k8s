-- Return only totals. Each initialized personal disk has at most one current
-- observation. Ignore receipts for a retired binding or a previous schedule.
WITH scheduled AS (
    SELECT h.coder_user_id, h.volume_name, h.init_pvc_uid, h.initialized_at,
           CASE WHEN p.enabled AND p.frequency <> 'manual'
                THEN 'lab-home-' || replace(h.coder_user_id::text, '-', '')
                ELSE 'coder-home-daily'
           END AS expected
    FROM homes h
    LEFT JOIN home_backup_settings p ON p.owner_id = h.coder_user_id
    WHERE h.status = 'READY' AND h.backend_kind = 'longhorn'
), health AS (
    SELECT CASE
        WHEN h.init_pvc_uid = '' OR h.volume_name = '' THEN 'missing'
        WHEN s.owner_id IS NULL AND h.initialized_at BETWEEN now() - interval '15 min' AND now()
            THEN 'initial'
        WHEN s.owner_id IS NULL THEN 'missing'
        WHEN s.observed_at NOT BETWEEN now() - interval '15 min' AND now() + interval '5 sec'
             OR s.last_success_at > s.observed_at THEN 'stale'
        WHEN s.state = 'failed' THEN 'failed'
        WHEN h.expected = 'coder-home-daily' AND s.last_success_at IS NULL
             AND h.initialized_at BETWEEN now() - interval '27 hours' AND now() THEN 'initial'
        WHEN h.expected = 'coder-home-daily' AND
             (s.last_success_at IS NULL OR s.last_success_at < now() - interval '30 hours') THEN 'late'
        WHEN s.state = 'unknown' THEN 'pending'
        ELSE 'current'
    END AS result
    FROM scheduled h
    LEFT JOIN home_backup_scheduled s
        ON s.owner_id = h.coder_user_id AND s.job_name = h.expected
       AND s.volume = h.volume_name AND s.pvc_uid = h.init_pvc_uid
)
SELECT json_build_object(
    'total', count(*),
    'current', count(*) FILTER (WHERE result = 'current'),
    'initial', count(*) FILTER (WHERE result = 'initial'),
    'pending', count(*) FILTER (WHERE result = 'pending'),
    'missing', count(*) FILTER (WHERE result = 'missing'),
    'stale', count(*) FILTER (WHERE result = 'stale'),
    'failed', count(*) FILTER (WHERE result = 'failed'),
    'late', count(*) FILTER (WHERE result = 'late')
) FROM health;
