-- R14F: pre-R14 initial provisioning wrote the target budget into
-- homes.hard_limit_bytes before any identity/volume/export evidence existed.
-- Clear only records that have a real pending provision task and no evidence
-- of an applied home. Confirmed READY identities and in-flight resizes have a
-- volume/UID/project and a known enforcement value, so they are preserved.
UPDATE homes h
SET hard_limit_bytes = NULL,
    updated_at = now()
WHERE h.status = 'PROVISIONING'
  AND h.hard_limit_bytes IS NOT NULL
  AND COALESCE(h.volume_name, '') = ''
  AND h.uid IS NULL
  AND h.gid IS NULL
  AND h.project_id IS NULL
  AND (h.enforce = '' OR h.enforce IS NULL
       OR h.enforce NOT IN ('project-quota','filesystem-quota','project_quota','filesystem_quota'))
  AND EXISTS (
      SELECT 1 FROM storage_tasks t
      WHERE t.coder_user_id = h.coder_user_id
        AND t.status IN ('PENDING','LEASED')
        AND COALESCE(t.operation, 'provision') = 'provision'
  );
