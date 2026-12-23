-- Only a successful, explicit administrator action makes a new account
-- managed. A login, default budget or display name cannot do that.
CREATE SEQUENCE IF NOT EXISTS student_home_uid
    AS integer MINVALUE 200000 MAXVALUE 999999 START WITH 200000 NO CYCLE;

CREATE TABLE IF NOT EXISTS student_enrollments (
    owner_id uuid PRIMARY KEY REFERENCES home_identities(owner_id) ON DELETE CASCADE,
    actor_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    profile text NOT NULL CHECK (profile IN ('starter','research')),
    initial_task_id uuid NOT NULL UNIQUE REFERENCES storage_tasks(task_id),
    enrolled_at timestamptz NOT NULL,
    CHECK (actor_id <> owner_id)
);
