# R31N bulk desired public claims (W2)

Product `07954f5`.

`GET /internal/v1/runtime/desired-state` each `users[]` now has:

```json
"public_volume_claims": ["models","datasets"]
```

- Always present for each user; default `[]` for unapproved/missing config.
- Source is exactly `Server.PublicVolumeClaims`, the same server-controlled
  `LAB_PUBLIC_VOLUME_CLAIMS` map used by admission Decision; no DB budget/Pod label/template/
  user input can add claims.
- Only fixed `models`/`datasets`; no paths, backups, arbitrary claims or cross-owner values.
- These are static `requests.storage=1Gi` PVC accounting items, not user NAS capacity.
  Runtime should add 1 PVC + 1073741824 bytes per approved claim to the existing Home/SSD
  namespace hard accounting. Home personal capacity/limits do not change.
- Table: Home1Gi none=1PVC/1Gi; +models=2/2Gi; +models+datasets=3/3Gi; Home100Gi
  +both=3/102Gi (old independent SSD rules unchanged).
- Approved claims still read-only; Runtime must not auto-create arbitrary NFS volumes.

Example desired user fragment:

```json
{"user_id":"<approved-uuid>","home":{"claim":"home-..."},"public_volume_claims":["models"]}
{"user_id":"<plain-uuid>","home":{"claim":"home-..."},"public_volume_claims":[]}
```
