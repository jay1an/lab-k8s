# R15 environments and image requests

## Migrations

- `0008_r15_environments.sql`: `gpu_types`, `environments`, immutable
  `environment_versions`, `image_requests`.
- `0009_r15_version_status_reason.sql`: deprecate/revoke reason.

All additive; existing v1.1 tables/budgets/tasks untouched. T4 is seeded with
`capacity_known=false, total=NULL, available=NULL`; the catalog never reports unknown
capacity as free capacity.

## API (incremental; contract commit 7b56d8f)

- `GET /gpu-types`: catalog only; no request/grant integration yet.
- `GET /environments`, `GET /environments/{id}`: normal users see published versions
  only; admin sees all.
- `GET/POST /image-requests`, `GET /image-requests/{id}`, `POST .../cancel`:
  own requests only; cancel only pending/reviewing.
- `GET /admin/image-requests`, `POST .../review`, `POST .../progress`:
  Lab admins only. `available` requires a delivered **published** version of the
  request's `base_environment`; approve is not “built”.
- `GET/POST /admin/environments`, `POST .../versions`, `POST .../publish`,
  `POST .../status`: admin-only. Publish requires an immutable digest image_ref,
  build + verification evidence, and official Coder template/version. Existing
  published versions cannot be edited; deprecate/revoke only with reason.

All writes use the existing Coder session/admin check and error envelope; no user
Dockerfile/RUN/URL is executed and no credentials/commands are returned.

## Version states

`draft → testing → published`; only `published` is visible/new-usable; `deprecated`
is retained but hidden from the normal catalog; `revoked` is retained and cannot be
published again. Image/template fields are immutable; a change requires a new version row.

## Rollout/rollback

Apply 0008 then 0009 on service start. Old binaries ignore the new tables. Roll back
the binary first; do not drop version/request history. If the schema must be rolled
back, stop writes and back up; dropping `image_requests`/`environment_versions`
destroys audit history and is not recommended. Seed T4 remains capacity-unknown until
W1 supplies verified inventory.

## Not implemented / blocked

GPU request/approval/grant/reservation/decision wiring and real GPU capacity are not
implemented in this increment. `gpu-types` is a read-only catalog; existing v1.1
`/requests` still lacks trusted GPU type selection. Do not use it to claim 3090/4090/A100
allocation. Contract schemas are frozen for W3/W4; W1 inventory metadata and the
policy GPU wiring remain required.
