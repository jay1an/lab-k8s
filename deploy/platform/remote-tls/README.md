# Remote access and TLS acceptance package (W1 R43)

- `WIN-TEST.md` + `external-self-test.ps1`: paste-ready off-campus sheet for `win-test`, run once
  with VPN off and once with VPN on; DNS servers, three domains, system-trust HTTPS, browser
  login/logout, web terminal, app and isolation; `100.64.0.1` reported separately.
- `renewal-readonly.sh`: root-only read-only inventory of the current certificate expiry,
  timers/services, cron, ACME directories and Caddy `load_files` paths; never prints keys/secrets.
- `vps-8443.sh`: conditional normal-client/VPS-local TLS triage, limited to the VPS hostname and
  port 8443, used only when that control-plane handshake blocks remote access.
- `docs/reports/W1-R43.md`: observations, boundaries, certificate/renewal status, commands and
  pending field checks.
