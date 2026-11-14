# Screenshots

All images come from the production build, served by the loopback portal proxy
(`127.0.0.1:4180`) and rendered by headless Chromium through CDP
(`integration/capture.cjs`). CDP is used instead of the command-line screenshot
mode because it supports a real 390 px viewport and click-driven dialogs.

Sets:

- **01–13: fixture preview.** The amber Preview banner is part of the product;
  every value is synthetic.
- **14–21: live Lab API.** Real `lab-policy` from `coordination-round4-v1`
  (128e814), isolated PostgreSQL, loopback fake Coder for session verification.
  These are real API responses, not fixtures.

| File | Set | Viewport | What it shows |
| --- | --- | --- | --- |
| `01-overview-basic.png` | fixture | 1440×1150 | identity, Home ready, quota, pools |
| `02-overview-onboarding.png` | fixture | 1440×1250 | Home NOT_CONFIGURED, launch blocked |
| `03-overview-narrow.png` | fixture | 390×844 | real phone-width layout, stacked nav |
| `04-requests-list.png` | fixture | 1440×1000 | status filters and request table |
| `05-request-new.png` | fixture | 1440×1400 | request form, Scratch disabled note |
| `06-request-detail.png` | fixture | 1440×1000 | pending request with withdraw action |
| `07-grants.png` | fixture | 1440×1000 | active and expired grants |
| `08-storage.png` | fixture | 1440×1300 | Home blocked, Scratch not enabled, Cache |
| `09-admin-approvals.png` | fixture | 1440×1200 | queue including a disabled "Your request" |
| `10-admin-users.png` | fixture | 1440×1050 | tier/status/limits list |
| `11-admin-user-home-failed.png` | fixture | 1440×1450 | editable entitlement, failed Home retry |
| `12-admin-audit.png` | fixture | 1500×1050 | audit table and filter |
| `13-api-unavailable.png` | live, dead API | 1200×800 | explicit error, no fixture fallback |
| `14-live-overview.png` | live | 1440×1150 | real `/me`: Home not configured, Scratch disabled, account details collapsed |
| `15-live-requests.png` | live | 1440×1050 | real pending/approved requests |
| `16-live-grants.png` | live | 1440×1000 | real active grant with window and uses |
| `17-live-approvals.png` | live | 1440×1250 | real queue; admin's own request has Review disabled |
| `18-live-approve-dialog.png` | live | 1440×1250 | approval dialog with time window and reason |
| `19-live-storage.png` | live | 1440×1300 | real Home NOT_CONFIGURED and Scratch allowance disclosure |
| `20-live-390-overview.png` | live | 390×844 | phone-width overview |
| `21-live-390-approve-dialog.png` | live | 390×844 | phone-width dialog, sticky footer, focus visible |

Notes:

- `13` uses a second proxy instance pointed at an unreachable API so the error
  state is reproducible without touching the live stack.
- Modal states are captured by clicking; the dialog traps Tab focus, restores
  focus on close, and keeps its footer visible while the body scrolls.
- The live set uses synthetic users `demo-member`, `demo-admin` and
  `demo-advanced` in an isolated database; no real account or cluster object is
  involved.
