-- Immutable initial selections are part of registration replay. The current
-- settings have their own version and survive a later change or graduation.
ALTER TABLE member_registrations ADD COLUMN IF NOT EXISTS initial_access jsonb NOT NULL DEFAULT '{}';

-- Registration IDs are unrelated to student names or Cloud identifiers.
CREATE TABLE IF NOT EXISTS student_services (
    id uuid PRIMARY KEY,
    username text UNIQUE NOT NULL,
    idp_id uuid UNIQUE NOT NULL,
    owner_id uuid UNIQUE REFERENCES subjects(coder_user_id),
    actor_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    revision bigint NOT NULL DEFAULT 1 CHECK(revision > 0),
    settings jsonb NOT NULL,
    observed jsonb NOT NULL DEFAULT '{}',
    stage text NOT NULL DEFAULT 'queued' CHECK (stage IN
        ('queued','ready','portal','cloud','teacher','disk','blocked','retry','checking','retiring','graduated')),
    issue text NOT NULL DEFAULT '',
    retirement text NOT NULL DEFAULT '' CHECK(retirement IN ('','checking','retiring','graduated')),
    leased_until timestamptz,
    lease uuid,
    next_check timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    CHECK((lease IS NULL)=(leased_until IS NULL)),
    CHECK(owner_id IS NULL OR actor_id<>owner_id),
    CHECK((retirement='graduated')=(completed_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS student_services_queue ON student_services(next_check)
    WHERE stage NOT IN ('ready','graduated','blocked');

-- Revocation never invalidates the immutable receipt for the retained disk.
CREATE TABLE IF NOT EXISTS student_exchange_volumes (
    storage_id text PRIMARY KEY REFERENCES exchange_bindings(storage_id),
    pvc_uid uuid NOT NULL UNIQUE,
    volume_handle text NOT NULL UNIQUE
);

-- The extra job permission is acknowledged only after the per-namespace
-- package CA, network rules and controller RBAC have been checked.
CREATE OR REPLACE VIEW active_student_training AS
    SELECT p.owner_id FROM student_services p
    JOIN member_registrations r ON r.request_id=p.id AND r.coder_user_id=p.owner_id
        AND r.activated_at IS NOT NULL AND r.academic_role='student' AND r.idp_id=p.idp_id
    JOIN student_enrollments e ON e.owner_id=p.owner_id
    JOIN subjects s ON s.coder_user_id=p.owner_id
    JOIN budgets b ON b.coder_user_id=p.owner_id
    JOIN homes h ON h.coder_user_id=p.owner_id AND h.status='READY' AND h.initialized
    WHERE s.status='active' AND s.tier IN ('gpu','advanced') AND b.gpu_standard>0
    AND p.settings->>'gpus' IN ('1','2') AND p.observed->'training'='true'::jsonb
    AND p.retirement='' AND s.username=p.username AND NOT s.is_admin
    AND NOT EXISTS(SELECT FROM platform_admins WHERE coder_user_id=p.owner_id);
