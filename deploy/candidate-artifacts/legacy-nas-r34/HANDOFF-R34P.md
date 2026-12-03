# R34P retirement control flow (W2)

Product `04f31d2`.

- `execute` accepts the real starting state (workspace running, reservation COMMITTED, known
  controller) and proceeds in phases:
  1. validate exact Coder identity/owner/workspace, normal Lab-admin OIDC browser PATCH to
     suspend Policy, official Coder `PUT /users/{id}/status/suspend`, then official
     `POST /workspaces/{id}/builds {transition:stop}` and poll stopped;
  2. re-read the workspace/owner before destructive work; only then official
     `POST builds {transition:delete}`, poll the returned delete build id (not DELETE workspace);
  3. Keycloak exact `lab-candidate` account: disable, logout, delete; then official Coder
     `DELETE /users/{id}`.
- Checkpoint records phases (`policy_suspended`, `coder_suspended`, `workspace_stopped`,
  `workspace_deleted`, `idp_deleted`, `coder_deleted`), so a post-workspace IdP failure resumes
  without stopping/deleting an already removed workspace. A complete checkpoint refuses repeat.
- `plan/check` stay read-only; static snapshot is whitelist, execute re-observes live objects.
- Coder/Policy public HTTPS uses candidate CA with redirect rejection; API redirects are refused
  before forwarding headers. Keycloak only `keycloak.lab-idp-candidate.svc:8080`.
- Policy suspend uses `common.browser_for(old_admin(), admin=True)` (cookie + CSRF), never a
  Bearer token; Coder owner maintenance session is separate and only for Coder operations.
- Coder roles `[member]` are accepted; only real admin roles/platform_admins are refused.

W3/coordinator still owns final real pod/controller and Policy-ledger observation before the
destructive delete; the tool does not SQL-release reservations or treat labels as authorization.
