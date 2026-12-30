-- Nothing in the admission, reservation, or release predicates depends on
-- these tables. Only executions admitted by the new writer are included.
-- In particular, do not turn old reservation or cleanup times into usage.
CREATE TABLE IF NOT EXISTS gpu_credit_runs (
    source text NOT NULL CHECK (source IN ('training','workspace')),
    run_id uuid NOT NULL,
    owner_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    workspace_id uuid,
    build_id uuid,
    gpu_type_id text NOT NULL,
    cards integer NOT NULL CHECK (cards>0),
    rate_version text NOT NULL,
    points_per_hour integer NOT NULL CHECK (points_per_hour>=0),
    period text NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[012])$'),
    opened_at timestamptz NOT NULL,
    max_seconds integer NOT NULL CHECK (max_seconds>=0),
    queue_seconds integer NOT NULL CHECK (queue_seconds>=0),
    closed_at timestamptz,
    outcome text NOT NULL DEFAULT '',
    stop_at timestamptz,
    stop_checks smallint NOT NULL DEFAULT 0,
    PRIMARY KEY (source,run_id),
    CHECK ((source='workspace')=(workspace_id IS NOT NULL AND build_id IS NOT NULL)),
    CHECK ((outcome='')=(closed_at IS NULL))
);
CREATE INDEX IF NOT EXISTS gpu_credit_owner_month ON gpu_credit_runs(owner_id,period,opened_at DESC);
CREATE INDEX IF NOT EXISTS gpu_credit_open ON gpu_credit_runs(opened_at) WHERE closed_at IS NULL;
CREATE INDEX IF NOT EXISTS gpu_credit_stop_check ON gpu_credit_runs(closed_at)
    WHERE source='workspace' AND outcome='stopped' AND stop_at IS NULL AND stop_checks<5;

-- One entry per observed container lifetime. Retried snapshots extend a
-- watermark. A replacement Pod can overlap its predecessor, so summaries
-- take the interval union before multiplying by the frozen card count.
CREATE TABLE IF NOT EXISTS gpu_credit_spans (
    source text NOT NULL,
    run_id uuid NOT NULL,
    pod_uid text NOT NULL,
    started_at timestamptz NOT NULL,
    confirmed_at timestamptz NOT NULL,
    ended_at timestamptz,
    PRIMARY KEY (source,run_id,pod_uid,started_at),
    FOREIGN KEY (source,run_id) REFERENCES gpu_credit_runs(source,run_id) ON DELETE CASCADE,
    CHECK (confirmed_at>=started_at AND (ended_at IS NULL OR ended_at>=started_at))
);

-- A standing allowance applies until the next change. A one-month addition
-- has its own idempotency key and never alters the standing allowance.
CREATE TABLE IF NOT EXISTS gpu_credit_allowances (
    owner_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    period text NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[012])$'),
    monthly_credits integer NOT NULL CHECK (monthly_credits BETWEEN 0 AND 1000000),
    PRIMARY KEY(owner_id,period)
);
CREATE TABLE IF NOT EXISTS gpu_credit_additions (
    request_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    period text NOT NULL CHECK (period ~ '^[0-9]{4}-(0[1-9]|1[012])$'),
    credits integer NOT NULL CHECK (credits BETWEEN 1 AND 1000000),
    actor_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 500),
    created_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS gpu_credit_addition_month ON gpu_credit_additions(owner_id,period);
