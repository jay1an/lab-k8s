-- One read-only snapshot. Keep backups, placement and ownership independent. Return only counts.
SELECT json_build_object(
    'receipts', (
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
        ) FROM health
    ),
    'locations', (
        -- Match the current Home, not a previous volume on the same account.
        -- The portal's placement freshness window is 120 seconds. A backup
        -- or a recent usage sample must never extend it.
        WITH placement AS (
            SELECT CASE
                WHEN l.owner_id IS NULL AND h.initialized_at BETWEEN now() - interval '2 min' AND now()
                    THEN 'initial'
                WHEN l.owner_id IS NULL THEN 'missing'
                WHEN l.observed_at > now() + interval '5 sec' THEN 'invalid'
                WHEN l.observed_at < now() - interval '2 min'
                     OR l.observed_at < h.initialized_at THEN 'stale'
                WHEN jsonb_typeof(l.nodes) IS DISTINCT FROM 'array' THEN 'invalid'
                WHEN jsonb_array_length(l.nodes) = 0 OR EXISTS (
                    SELECT FROM jsonb_array_elements(l.nodes) n
                    WHERE coalesce(n->>'name','') = '' OR n->>'disk_path' IS DISTINCT FROM '/data/longhorn'
                ) OR jsonb_array_length(l.nodes) <> (
                    SELECT count(DISTINCT n->>'name') FROM jsonb_array_elements(l.nodes) n
                ) THEN 'invalid'
                ELSE 'current'
            END AS result
            FROM homes h
            LEFT JOIN home_storage_locations l ON l.owner_id=h.coder_user_id
                AND l.volume_name=h.volume_name AND l.kind=h.backend_kind
            WHERE h.status='READY' AND h.backend_kind='longhorn'
        )
        SELECT json_build_object(
            'total',count(*),
            'current',count(*) FILTER (WHERE result='current'),
            'initial',count(*) FILTER (WHERE result='initial'),
            'missing',count(*) FILTER (WHERE result='missing'),
            'stale',count(*) FILTER (WHERE result='stale'),
            'invalid',count(*) FILTER (WHERE result='invalid')
        ) FROM placement
    ),
    'bindings', (
        -- Follow lab-policy/internal/store/storage_identity.go. A UID on one disk
        -- cannot be someone else's GID. A registered member may have UID <> GID.
        WITH bindings(member, uid, gid) AS (
            SELECT owner_id, uid, gid FROM home_identities
            UNION ALL SELECT coder_user_id, uid, gid FROM homes
                WHERE uid IS NOT NULL OR gid IS NOT NULL OR (backend_kind='longhorn' AND status='READY')
            UNION ALL SELECT owner_id, uid, gid FROM ssd_identities
            UNION ALL SELECT coder_user_id, posix_uid, NULL::integer FROM exchange_bindings
        ), numbers(member, n) AS (
            SELECT member, uid FROM bindings
            UNION SELECT member, gid FROM bindings
        ), shared AS (
            SELECT n FROM numbers WHERE n IS NOT NULL GROUP BY n HAVING count(*) > 1
        ), owners AS (
            SELECT member, count(DISTINCT uid) > 1 OR count(DISTINCT gid) > 1 AS changed
            FROM bindings GROUP BY member
        ), disks(member, kind, pvc, volume) AS (
            -- Count active and retained evidence for the same disk only once.
            -- A Home and an exchange disk remain distinct within one account.
            SELECT coder_user_id, 'home', init_pvc_uid, volume_name FROM homes
                WHERE init_pvc_uid <> '' OR volume_name <> ''
            UNION SELECT coder_user_id, 'exchange', pvc_uid, volume_handle FROM exchange_bindings
                WHERE phase = 'ready' OR pvc_uid <> '' OR volume_handle <> ''
            UNION SELECT b.coder_user_id, 'exchange', v.pvc_uid::text, v.volume_handle
                FROM student_exchange_volumes v JOIN exchange_bindings b USING (storage_id)
        ), volumes AS (
            SELECT member, kind, pvc, volume,
                pvc <> '' AND count(*) OVER (PARTITION BY pvc) > 1 AS shared_claim,
                volume <> '' AND count(*) OVER (PARTITION BY volume) > 1 AS shared_volume,
                count(*) OVER (PARTITION BY member, kind) > 1 AS replaced
            FROM disks
        ), inconsistent AS (
            SELECT member FROM volumes WHERE kind = 'exchange' AND (
                replaced OR volume <> 'pvc-' || pvc OR pvc = '00000000-0000-0000-0000-000000000000'
                OR pvc !~ '^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$'
            )
        ), ready AS (
            -- Only a completed Longhorn home requires a registration and a matching
            -- initialization and provisioning receipt. A legacy NFS home still
            -- reserves its numbers, but does not use a Longhorn initialization.
            SELECT h.coder_user_id AS member, (
                h.initialized AND h.initialized_at IS NOT NULL AND h.init_pvc_uid <> ''
                AND i.uid = h.uid AND i.gid = h.gid AND h.init_uid = i.uid AND h.init_gid = i.gid
                AND h.namespace = 'coder-u-' || h.coder_user_id::text
                AND h.claim = 'home-' || replace(h.coder_user_id::text, '-', '')
                AND h.volume_name <> '' AND h.hard_limit_bytes > 0
                AND t.coder_user_id = h.coder_user_id AND t.status = 'READY'
                AND t.namespace = h.namespace AND t.quota_bytes = h.hard_limit_bytes
                AND t.receipt @> jsonb_build_object(
                    'task_id', t.task_id, 'coder_user_id', h.coder_user_id, 'status', 'READY',
                    'claim', h.claim, 'namespace', h.namespace, 'volume', h.volume_name,
                    'uid', h.uid, 'gid', h.gid, 'hard_limit_bytes', h.hard_limit_bytes,
                    'longhorn', jsonb_build_object(
                        'pvc_uid', h.init_pvc_uid, 'pv_name', h.volume_name,
                        'capacity_bytes', h.hard_limit_bytes, 'bound', true
                    )
                )
            ) IS TRUE AS confirmed
            FROM homes h
            LEFT JOIN home_identities i ON i.owner_id = h.coder_user_id
            LEFT JOIN storage_tasks t ON t.task_id = h.provision_task_id
            WHERE h.status = 'READY' AND h.backend_kind = 'longhorn'
        ), members AS (
            SELECT CASE
                WHEN member IN (SELECT member FROM numbers JOIN shared USING (n)) THEN 'shared'
                WHEN member IN (SELECT member FROM numbers WHERE n < 10000 OR n = 65534 OR n >= 2147483647) THEN 'invalid'
                WHEN member IN (SELECT member FROM volumes WHERE shared_claim OR shared_volume) THEN 'reused'
                WHEN changed THEN 'changed'
                WHEN confirmed IS FALSE OR member IN (SELECT member FROM inconsistent) THEN 'unconfirmed'
                ELSE 'ok'
            END AS result
            FROM owners LEFT JOIN ready USING (member)
        )
        SELECT json_build_object(
            'total', count(*),
            'ok', count(*) FILTER (WHERE result = 'ok'),
            'shared', count(*) FILTER (WHERE result = 'shared'),
            'invalid', count(*) FILTER (WHERE result = 'invalid'),
            'reused', count(*) FILTER (WHERE result = 'reused'),
            'changed', count(*) FILTER (WHERE result = 'changed'),
            'unconfirmed', count(*) FILTER (WHERE result = 'unconfirmed')
        ) FROM members
    )
);
