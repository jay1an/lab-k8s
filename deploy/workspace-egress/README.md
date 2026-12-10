# Workspace egress probe (W1)

Run inside the approved **CPU** test workspace first; reuse for GPU and the other compute node.

```sh
python3 egress-probe.py --timeout 8 --output /tmp/egress-$(date +%s).json
```

- Always **direct**: all `http_proxy/https_proxy/all_proxy` variants are removed and curl uses
  `--noproxy '*'`. There is no proxy-comparison mode; a personal proxy cannot mask workspace
  egress.
- Probe commands run from a temporary `HOME` with a small allowlisted environment. Git uses isolated global and system config,
  no prompts/hooks, `PIP_CONFIG_FILE=/dev/null`, temporary `PIP_CACHE_DIR`, and
  `--no-cache-dir`; no user config/cache is used. Temporary clone/download/wheel artifacts are
  removed in `finally`.
- `--no-network` performs the tool/schema check only; network results are marked skipped.

The **required field checks** are the small `curl` download, the shallow GitHub clone, and the
trusted PyPI dependency download. The dependency check uses the installed `pip` command when
available and records the launcher. Their statuses are in `summary` and the process exits non-zero
if any of the three fails; each retains its own diagnostic. DNS/TLS/HTTP failures and
401 (`http_reached_auth_required`) and 403 (`http_reached_forbidden`) are reported separately. An anonymous response is not a successful model
call. Anonymous model endpoints are reachability checks only; actual Codex/Claude/dsh tasks use
the authorized test account and are recorded separately.

No credentials are read or printed; proxy env is reduced to presence/key names and command output
is sanitized for URL userinfo and token/password/secret/authorization values.

See `docs/reports/W1-EGRESS-R1.md` for the exact command, test command and limitations.
