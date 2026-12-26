-- A private pair of views of an existing Home. No exchange entitlement or
-- second PVC. Keep the binding until Cloud access and its DAV pod are gone.
CREATE TABLE IF NOT EXISTS student_project_views (
    student_id uuid PRIMARY KEY REFERENCES student_services(id),
    owner_id uuid NOT NULL UNIQUE REFERENCES subjects(coder_user_id),
    view_id text NOT NULL UNIQUE CHECK(view_id ~ '^[0-9a-f]{32}$'),
    volume_name text NOT NULL CHECK(volume_name ~ '^pvc-[0-9a-f]{8}-([0-9a-f]{4}-){3}[0-9a-f]{12}$'),
    posix_uid integer NOT NULL CHECK(posix_uid BETWEEN 200000 AND 999999),
    created_at timestamptz NOT NULL DEFAULT now()
);
