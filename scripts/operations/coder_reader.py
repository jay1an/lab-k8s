"""Only the existing read-only credential can be used for account lookups."""

import base64
import datetime as dt
import http.client
import json
import re

from member_contract import CODER

SCOPES = sorted(['workspace:read', 'template:read', 'user:read'])


def require(ok, message):
    if not ok:
        raise ValueError(message)


def metadata(kube, owner_file):
    secret = json.loads(kube('-n', 'lab-policy', 'get', 'secret', 'lab-policy-coder-read', '-o', 'json'))
    token = base64.b64decode(secret['data']['token'], validate=True).decode()
    return inspect(kube, owner_file, token), token


def inspect(kube, owner_file, token):
    key = token.partition('-')[0]
    require(re.fullmatch('[a-zA-Z0-9]{10}', key), 'invalid key ID')
    # Select only key metadata. No secret in argv or SQL.
    query = f"""BEGIN READ ONLY;
    SELECT json_build_object('expiry',expires_at,'scopes',scopes,'owner',user_id)
    FROM api_keys WHERE id='{key}' AND token_name LIKE 'policy-ro-%';
    COMMIT;"""
    row = json.loads(
        kube(
            '-n',
            'lab-candidate-r8',
            'exec',
            '-i',
            'postgres-0',
            '--',
            'sh',
            '-c',
            'exec psql -XqAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d coder_candidate_r8',
            data=query.encode(),
        )
    )
    owner = json.loads(owner_file.read_text())
    require(row['owner'] == owner['user_id'] and sorted(row['scopes']) == SCOPES, 'owner or scopes changed')
    return dt.datetime.fromisoformat(row['expiry'])


def get(path, kube, owner_file):
    expiry, token = metadata(kube, owner_file)
    require(expiry > dt.datetime.now(dt.timezone.utc), 'expired read credential')
    return fetch(path, kube, token)


def fetch(path, kube, token):
    ip = kube('get', 'svc', 'coder', '-n', CODER, '-o', 'jsonpath={.spec.clusterIP}').decode()
    require(re.fullmatch(r'172\.21\.\d+\.\d+', ip), 'unexpected Coder service')
    conn = http.client.HTTPConnection(ip, 3000, timeout=10)
    try:
        conn.request('GET', '/api/v2/' + path, headers={'Coder-Session-Token': token})
        response = conn.getresponse()
        require(response.status == 200, 'Coder read check failed')
        return json.load(response)
    finally:
        conn.close()
