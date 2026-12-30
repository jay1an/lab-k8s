"""The same readiness query for the database template, recovery, deployment and diagnostics."""

# TCP avoids a false positive while the image's initial, socket-only server is up.
# The normal pod already receives these variables via its postgres-auth secret.
# A drill uses a short-lived pgpass file on tmpfs and the same SQL and TCP path.
SQL = "SELECT NOT pg_is_in_recovery() AND NOT current_setting('transaction_read_only')::boolean"
PROBE_SCRIPT = f'''set -eu
if [ -n "${{POSTGRES_PASSWORD:-}}" ]; then export PGPASSWORD="$POSTGRES_PASSWORD"; fi
export PGCONNECT_TIMEOUT=2 PGOPTIONS="-c statement_timeout=1200"
ready=$(psql -XqAtw -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5432 -U "$POSTGRES_USER" -d postgres -c "{SQL}" 2>/dev/null)
[ "$ready" = t ]'''
PROBE = {
    'exec': {'command': ['sh', '-ec', PROBE_SCRIPT]},
    'periodSeconds': 5, 'timeoutSeconds': 4, 'successThreshold': 1, 'failureThreshold': 2,
}
