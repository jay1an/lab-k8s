# R31J Decision Home facts (W2)

Product `3fbc81e`.

Allowed `/internal/v1/admission/decide` now always includes, from the trusted Home row:

```json
"constraints": {
  "home_claim": "home-<uuid32>",
  "home_volume": "lab-home-<uuid32> or registered volume",
  "home_uid": 10001,
  "home_gid": 10001,
  "home_class": "lab-home-longhorn or empty for legacy NFS",
  "volume_claims": ["home-<uuid32>", "(SSD claim if READY)"],
  "public_volume_claims": ["models" and/or "datasets" if server-approved]
}
```

- `home_claim` uses the registered claim; for legacy NFS rows with empty claim, the
  deterministic owner claim (`home-<uuid32>`) is used; no user/template input.
- Missing Home volume/UID/GID or a Longhorn Home missing storageClass/CSI -> deny with
  `HOME_NOT_READY`; no partial allow.
- NFS `${storageClass}` may be empty; no forced Longhorn class.
- Wrong owner/identity still denied by existing binding/reservation checks.
- Public claims config (`LAB_PUBLIC_VOLUME_CLAIMS`) is unchanged; `volume_claims` remains
  Home/SSD only. Runtime must require these Home fields; old decisions without them cannot
  be interpreted as approved Home.
