# R46 identity isolation tests

`bash deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_identity/run.sh`

The script creates a fresh Nextcloud 34 instance from
`/home/jay1an/coder/development/target/review-r45.Q8MXYK2w/prep.sh` (the PHP
runtime prepared by the central `php.sh` cache), overlays W3's `lib/Identity`
on the central baseline app, enables it, and runs `test_identity.php` against
real Nextcloud user/group/session services in the temporary instance. It removes
its temporary instance afterwards. No real accounts, files, cluster, NAS,
credentials or public endpoints are used.

Covered: same display name disambiguation; trusted/name fallback and editable
display names; missing/disabled accounts; multiple advisors; dual student/teacher
roles; self-review and cross-advisor denial; assigned vs unrelated teacher;
revocation while a session remains; admin reassignment/audit before/after;
historical name snapshot after rename; paginated people/bindings/audit;
batch preflight and failure rollback; reused login/UID after deletion; admin
role, actor/session checks, reason validation and fail-closed group removal.
The fixture names are synthetic.
