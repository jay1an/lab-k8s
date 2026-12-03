# R34Q retirement closure (W2)

Product `a6d537d`.

- Keycloak admin token uses the real controlled `self.opener.open(req)` path (candidate CA,
  no-redirect); tests patch `build_opener` and exercise the same branch.
- After official stop and before delete build, `observe_stopped` re-reads:
  - Coder workspace owner/status (must be stopped);
  - `pods`, `deployments`, `statefulsets`, `daemonsets` in
    `coder-u-<member-uuid>` (any item blocks);
  - Policy admin `reserved` counters via normal Lab-admin browser (any >0 blocks).
  On block: account/volume retained, checkpoint shows why, no delete build.
- Workspace delete requires the official `POST builds {transition:delete}` response to contain
  a build id; only `workspacebuilds/{id}.status=deleted` confirms. `stopped`, a missing build id,
  exceptions, cancel/fail, or timeout are not deletion and retain the account.
- Resume: if checkpoint already records `workspace_deleted`, skip Coder stop/observe/delete
  entirely and continue at IdP/Coder account phases. Workspace-stopped but not deleted is
  re-observed before delete; pre-seeded stopped/RELEASED is not required.
- Keep exact identity whitelist, separate Lab admin browser vs Coder owner maintenance
  session, and checkpoint/audit phases.
