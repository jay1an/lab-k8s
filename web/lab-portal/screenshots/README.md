# Preview screenshots

All captures come from the production build served by `npm run preview` on the
control node (`127.0.0.1:4173`) over a local SSH tunnel, rendered by headless
Chromium (Microsoft Edge `--headless=new`) with `--virtual-time-budget=5000` so
the fixture adapter finishes loading before capture.

Every image is **fixture preview**, not live data: the amber banner is part of
the product, not an annotation added afterwards.

| File | Persona / state | Viewport | What it shows |
| --- | --- | --- | --- |
| `01-overview-basic.png` | basic | 1440×1150 | identity, Home ready, quota grid, pools |
| `02-overview-onboarding.png` | onboarding | 1440×1250 | Home NOT_CONFIGURED, launch blocked |
| `03-overview-narrow.png` | gpu | 492×1000 | narrow layout, stacked navigation |
| `04-requests-list.png` | basic | 1440×1000 | status filters and request table |
| `05-request-new.png` | basic | 1440×1400 | request form, Scratch disabled note |
| `06-request-detail.png` | basic | 1440×1000 | pending request with withdraw action |
| `07-grants.png` | basic | 1440×1000 | active/expired grants |
| `08-storage.png` | onboarding | 1440×1300 | Home blocked, Scratch not enabled, Cache |
| `09-admin-approvals.png` | admin | 1440×1200 | pending queue with review action |
| `10-admin-users.png` | admin | 1440×1050 | tier/status/limits list |
| `11-admin-user-home-failed.png` | admin | 1440×1450 | editable entitlement and failed Home with retry |
| `12-admin-audit.png` | admin | 1440×1050 | audit table and action filter |
| `13-api-unavailable.png` | live, no API | 1200×800 | explicit error, no fixture fallback |

Notes:

- Headless Chromium on this host clamps the window to a minimum inner width of
  492 CSS px, so the "narrow" capture is 492 px rather than a 390 px phone
  width. The mobile breakpoint (≤560 px) is what it exercises.
- The modals (approve, reject, withdraw, revoke) need interaction, so they are
  not in this set; their states are covered by tests and are reproducible in
  the preview by clicking Review / Withdraw / Revoke.
