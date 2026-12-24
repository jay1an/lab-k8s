-- Only provisioning metadata. No credential, password fingerprint or user supplied
-- email. The independent random binding is an internal OIDC correlation value.
CREATE TABLE IF NOT EXISTS member_registrations (
    request_id uuid PRIMARY KEY,
    binding uuid NOT NULL UNIQUE,
    username text NOT NULL UNIQUE CHECK (username=lower(username)),
    display_name text NOT NULL,
    academic_role text NOT NULL CHECK (academic_role IN ('student','teacher')),
    profile text NOT NULL CHECK (profile IN ('none','starter','research')),
    actor_id uuid NOT NULL REFERENCES subjects(coder_user_id),
    idp_id uuid UNIQUE,
    coder_user_id uuid UNIQUE REFERENCES subjects(coder_user_id),
    created_at timestamptz NOT NULL DEFAULT now(),
    activated_at timestamptz,
    linked_at timestamptz,
    CHECK (academic_role='student' OR profile='none'),
    CHECK (activated_at IS NULL OR idp_id IS NOT NULL),
    CHECK ((linked_at IS NULL)=(coder_user_id IS NULL)),
    CHECK (linked_at IS NULL OR activated_at IS NOT NULL)
);
