# R45 Keycloak Nextcloud client candidate

Read-only baseline: Keycloak 26.8.2, realm `lab-candidate`, no groups, Coder
client unchanged (new-domain callback only). Nextcloud 34.0.6 at
`http://192.168.1.205:8080`, maintenance off; HTTPS/cloud route is W1.

Create a confidential OIDC client `nextcloud` with the exact callback
`https://cloud.lab.apple1ab.site/apps/user_oidc/code`, S256 PKCE, no implicit
or direct grants. Add the `groups` membership mapper to the dedicated client
only (not to the Coder client). Create the five groups in
`keycloak-nextcloud-groups.json`; assign users only through the approved
administration path.

Nextcloud mapping (exact, no wildcard):

| Keycloak group | Nextcloud group | Access |
| --- | --- | --- |
| /lab-students, /lab-teachers | plugin-derived GID only | public datasets/models read-only, own account |
| /lab-library-admins | local group created/granted explicitly | approved public write path; requires student/teacher |
| /lab-nextcloud-admins | local group created/granted explicitly | eligibility only; actual NC admin separately |
| lab-platform-admins | none | Lab Policy only; never Nextcloud admin |

The local Nextcloud `admin` remains a separate emergency account and is not
mapped from Keycloak. A user may be both lab-library-admins and
lab-platform-admins only by separate explicit grants.

Before enabling OIDC provisioning, list Nextcloud local users and Keycloak
users by exact username/email. A collision is a stop: do not merge by email,
rename, or silently attach files. Map legacy accounts explicitly or keep them
local until an approved migration. Disable auto-provision until the collision
list is empty.

Revocation test matrix: remove lab-library-admins, verify write is denied;
sign out browser and re-login; revoke existing app passwords/client sessions
separately (Keycloak logout does not revoke Nextcloud app passwords). Test
ordinary student, teacher, delegated student maintainer, site admin, and local
admin. Keep Coder roles/client untouched.

Only /lab-students and /lab-teachers are auto-derived by user_oidc. Delegated groups are not auto-created; use group-gid.py for teacher/student GIDs and explicitly create/grant local delegated groups.
