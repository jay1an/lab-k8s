-- A namespace bootstrap receipt is scoped to one provisioned personal volume.
-- Enrollment alone, academic labels and an administrator flag never install it.
CREATE TABLE IF NOT EXISTS training_bindings (
    owner_id uuid PRIMARY KEY REFERENCES subjects(coder_user_id),
    volume_name text NOT NULL CHECK (volume_name <> ''),
    origin text NOT NULL CHECK (origin IN ('pilot', 'enrollment', 'administrator')),
    mode text NOT NULL CHECK (mode IN ('shared', 'single', 'approval', 'disabled')),
    revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
    retained_pin text NOT NULL DEFAULT '' CHECK (retained_pin='' OR retained_pin ~ '^[a-f0-9]{64}$'),
    installed_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE training_jobs ADD COLUMN IF NOT EXISTS retained_pin text NOT NULL DEFAULT ''
    CHECK (retained_pin='' OR retained_pin ~ '^[a-f0-9]{64}$');

-- The managed-student worker owns its own receipt. A pending change, retirement
-- or takeover must never fall back to an old binding on the same namespace.
CREATE OR REPLACE VIEW account_training_permissions AS
    SELECT owner_id, mode FROM student_training_permissions
    UNION ALL
    SELECT b.owner_id, CASE WHEN b.mode='shared' THEN '' ELSE b.mode END AS mode
    FROM training_bindings b
    JOIN subjects s ON s.coder_user_id=b.owner_id
    JOIN homes h ON h.coder_user_id=s.coder_user_id AND h.volume_name=b.volume_name
    WHERE b.mode<>'disabled' AND s.status='active' AND h.status='READY' AND h.initialized
      AND h.backend_kind='longhorn' AND h.storage_class='lab-home-longhorn'
      AND (b.origin='administrator')=EXISTS(SELECT FROM platform_admins a WHERE a.coder_user_id=b.owner_id)
      AND (b.origin<>'enrollment' OR EXISTS(SELECT FROM student_enrollments e WHERE e.owner_id=b.owner_id))
      AND NOT EXISTS(SELECT FROM student_services p WHERE p.owner_id=b.owner_id)
      AND NOT EXISTS(SELECT FROM exchange_bindings e WHERE e.coder_user_id=b.owner_id AND NOT e.identity_active);
