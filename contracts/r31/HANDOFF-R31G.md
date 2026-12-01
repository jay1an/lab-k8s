# R31G effective status (W2)

Product `657f1bb`.

- Sample age from official `collected_at` applies to every valid sub-source: if the outer
  sample is stale (>120s), `cpu.status`, `memory.status`, `disk.status` and valid
  `gpus_status`/rows are all `stale`, with original numbers/`collected_at` retained.
  unavailable/unknown is never promoted.
- `gpus_status` is normalized to exactly `none|fresh|stale|unavailable`:
  - `none` requires an actually empty array (confirmed zero);
  - `fresh/stale` with empty array -> `unavailable`;
  - `mismatch`/`unknown`/unsupported -> `unavailable`, `gpus=[]`;
  - any invalid GPU row clears the collection to `unavailable` and removes rows;
  - valid rows inherit age-adjusted status; no node-wide fallback.
- No change to fields, 5s budget, identity, config, public claims or authorization.
