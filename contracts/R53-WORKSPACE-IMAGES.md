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
