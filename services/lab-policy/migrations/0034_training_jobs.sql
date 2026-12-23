-- Jobs have no Coder workspace or build. An active phase holds a charge on
-- the same per-owner ledger until Runtime reports that all children retired.
CREATE TABLE IF NOT EXISTS training_jobs (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    request_key uuid NOT NULL,
    spec jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('submitted','preparing','queued','starting','running','stopping','succeeded','failed','timed_out','cancelled')),
    reason text NOT NULL DEFAULT '',
    phase text NOT NULL DEFAULT '' CHECK (phase IN ('','prepare','train')),
    outcome text NOT NULL DEFAULT '' CHECK (outcome IN ('','queued','succeeded','failed','timed_out','cancelled')),
    posix_uid integer NOT NULL CHECK (posix_uid BETWEEN 1000 AND 2147483646),
    volume_name text NOT NULL,
    grant_id uuid REFERENCES grants(id),
    extra_gpu_cards integer NOT NULL DEFAULT 0 CHECK (extra_gpu_cards IN (0,1)),
    contract text NOT NULL DEFAULT '',
    public_claims jsonb NOT NULL DEFAULT '[]'::jsonb,
    job_uid uuid,
    pod_uid uuid,
    deadline timestamptz,
    phase_seconds integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    ready_at timestamptz,
    started_at timestamptz,
    finished_at timestamptz,
    exit_code integer,
    log_tail text NOT NULL DEFAULT '' CHECK (octet_length(log_tail)<=16384),
    UNIQUE (owner_id,request_key),
    CHECK ((phase='') = (status IN ('submitted','queued','succeeded','failed','timed_out','cancelled'))),
    CHECK ((phase='') = (deadline IS NULL)),
    CHECK ((status='stopping') = (outcome<>'')),
    CHECK ((finished_at IS NOT NULL) = (status IN ('succeeded','failed','timed_out','cancelled'))),
    CHECK (pod_uid IS NULL OR job_uid IS NOT NULL),
    CHECK (phase<>'train' OR contract ~ '^[a-f0-9]{64}$')
);
CREATE UNIQUE INDEX IF NOT EXISTS training_one_active_owner ON training_jobs (owner_id) WHERE finished_at IS NULL;
CREATE INDEX IF NOT EXISTS training_owner_history ON training_jobs (owner_id,created_at DESC);
CREATE INDEX IF NOT EXISTS training_queue ON training_jobs (ready_at,created_at,id) WHERE finished_at IS NULL;
-- The GPU inventory refresh and both admission paths must see both consumers.
CREATE OR REPLACE VIEW live_card_holds AS
SELECT subject_id,grant_id,pool_id,gpu_type_id,gpu_standard,gpu_premium,extra_gpu_cards
FROM reservations WHERE state IN ('RESERVED','COMMITTED')
UNION ALL
SELECT owner_id,grant_id,'gpu-standard','tesla-t4-16gb',1,0,extra_gpu_cards
FROM training_jobs WHERE phase='train';
