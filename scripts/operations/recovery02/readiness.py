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
SELECTOR = {'app.kubernetes.io/name': 'postgres'}


def service_gates(spec):
    """A correct Pod probe cannot protect a Service that publishes unready Pods."""
    ports = spec.get('ports') or []
    return (spec.get('type') == 'ClusterIP' and spec.get('selector') == SELECTOR
            and spec.get('clusterIP') not in (None, '', 'None')
            and not spec.get('publishNotReadyAddresses') and len(ports) == 1
            and ports[0].get('port') == ports[0].get('targetPort') == 5432
            and ports[0].get('protocol') == 'TCP')


def endpoint_state(slices, uid):
    """Refuse a stale or additional backend. An empty slice is a transition, not proof of exclusion."""
    endpoints = [(item, ep) for item in slices for ep in item.get('endpoints') or []]
    if not endpoints:
        return None
    if not uid or len(endpoints) != 1:
        raise ValueError('unexpected database endpoint count')
    item, endpoint = endpoints[0]
    ports = item.get('ports') or []
    if (len(ports) != 1 or ports[0].get('port') != 5432 or ports[0].get('protocol') != 'TCP'
            or endpoint.get('targetRef', {}).get('uid') != uid):
        raise ValueError('unexpected database endpoint')
    conditions = endpoint.get('conditions') or {}
    if conditions.get('ready') is None:
        return None
    return conditions['ready'] is True and not conditions.get('terminating')
