CREATE TABLE IF NOT EXISTS home_identities (
    owner_id uuid PRIMARY KEY REFERENCES subjects (coder_user_id) ON DELETE CASCADE,
    uid integer NOT NULL,
    gid integer NOT NULL,
    linux_username text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (uid),
    UNIQUE (linux_username)
);
