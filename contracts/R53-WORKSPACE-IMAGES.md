# R53 workspace image catalog

The shared contract is `R15-ENVIRONMENTS.openapi.yaml` (`GET /workspace-images`).
The example response is `R53-WORKSPACE-IMAGES.example.json`.

W4 consumes this endpoint to generate existing Coder creation links with
`param.environment`; GPU model and card quota remain authoritative from
`/gpu-types`, `/me/gpu-authorizations` and Policy admission. Do not copy image
references or template variables into the portal.

## Publish-stage input generation

The Policy service token may have only public template/parameter read access.
Generate the non-sensitive catalog at publish time and refresh it atomically:

```bash
cd services/lab-policy
LAB_POLICY_DATABASE_URL=... \
LAB_POLICY_CODER_URL=... \
LAB_POLICY_CODER_TOKEN=... \
LAB_WORKSPACE_CATALOG_OUT=/etc/lab-policy/workspace-images.json \
LAB_WORKSPACE_CATALOG_TTL_HOURS=24 \
go run ./cmd/lab-policy-workspace-catalog
```

The generator uses the trusted Policy environment catalog plus read-only Coder
template/version/variables APIs. It writes only template/version IDs, approved
environment options, short labels, default/Jupyter booleans and image digests;
it refuses sensitive template variables. Set
`LAB_POLICY_WORKSPACE_IMAGES_CATALOG` to the generated path in Policy. The
member endpoint independently verifies Coder's active version and public
`environment` rich-parameter options, checks Policy's published digest and
pool/model mappings, hides closed pools and returns empty items when no
trusted options exist. Version drift, stale/expired input, missing mapping,
unpublished images and conflicts are not served.

W4 should regenerate its TypeScript client from the updated central
`contracts/R15-ENVIRONMENTS.openapi.yaml` using its existing openapi-typescript
method; W2 does not modify the portal worktree.

## Review, refresh and rollback

1. Register/verify the current template version in Policy (`coder_template_id`,
   `coder_template_version_id`), publish the environment version with its
   digest-pinned image and approved creation option. Historical published
   versions that do not match Coders current active version are skipped by the

## Review, refresh and rollback

1. Register/verify the current template version in Policy (`coder_template_id`,
   `coder_template_version_id`), publish the environment version with its
   digest-pinned image and approved creation option. Historical published
   versions that do not match Coder's current active version are skipped by the
   generator; they do not block a healthy current template.
2. Run the generator above to a temporary path. If no current approved options
   exist (for example only stale T4 records and no current CPU), the command
   fails and leaves the existing catalog file untouched. Never replace a valid
   catalog with an empty/stale result.
3. Review the generated file (template/version IDs, environment options, labels,
   default/Jupyter and digest-only mappings) and atomically install it at the
   path configured by `LAB_POLICY_WORKSPACE_IMAGES_CATALOG`; the service reads
   the file per request and verifies it against Coder active versions and public
   parameters. Current conflicting keys are omitted; a broken template does not
   block other healthy templates.
4. Rollback: keep the previous generated file, restore it atomically, and leave
   Policy environment/template records and Coder versions unchanged. If the
   catalog file is removed, the endpoint falls back to Policy + Coder public
   checks and refuses all items when those checks fail.
