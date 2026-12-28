"""Compare the two deployed Coder templates with the reviewed classroom profiles.

Only fixed, non-personal variable names may leave the database. Identity-based
grants are compared in aggregate, independent of the ordering of claim names.
"""

from hashlib import sha256
import json
from pathlib import Path
from uuid import UUID

from r71.versions import R79_ARCHIVES, TEMPLATES
from workspace_catalog import PROFILES

SOURCE = Path(__file__).resolve().parents[2] / 'deploy/workspace-templates/profiles.json'
READ = (
    '-n', 'lab-candidate-r8', 'exec', 'postgres-0', '--', 'psql', '-XqAt', '--no-password',
    '-v', 'ON_ERROR_STOP=1', '-U', 'coder_candidate_role', '-d', 'coder_candidate_r8', '-c',
)
CLAIMS = (
    'get', 'deployment', 'lab-policy', '-n', 'lab-policy', '-o',
    'jsonpath={.spec.template.spec.containers[0].env[?(@.name=="LAB_PUBLIC_VOLUME_CLAIMS")].value}',
)
SQL = """
BEGIN READ ONLY;
SET LOCAL statement_timeout='3s';
WITH active AS (
    SELECT t.name, v.id, encode(sha256(f.data),'hex') AS digest
    FROM templates t
    JOIN template_versions v ON t.active_version_id=v.id AND t.id=v.template_id
    JOIN provisioner_jobs j ON j.id=v.job_id
    JOIN files f ON j.file_id=f.id AND f.mimetype='application/x-tar'
    WHERE NOT t.deleted AND NOT v.archived AND t.name IN ('lab-cpu-small','lab-gpu-t4')
), variables AS (
    SELECT a.id, v.name, v.value,
        v.name IN (
            'compute_node','alternate_compute_nodes','workspace_image','gpu_model',
            'available_gpu_model','available_gpu_count','gpu_pool','pool_label_key',
            'default_cpu','default_memory','default_environment','image_catalog',
            'enable_vscode_web','enable_jupyterlab','environment_jupyterlab','enable_exchange',
            'coder_access_host','coder_public_gateway_ip','lab_policy_helper','enable_ssd',
            'enable_public_volumes','environment_gpu_models','pilot_owner_only','template_enabled',
            'approved_gpu_type_ids','gpu_runtime_class'
        ) AND NOT v.sensitive AS public,
        v.sensitive,
        v.sensitive OR v.value IS DISTINCT FROM v.default_value AS overridden
    FROM active a JOIN template_version_variables v ON a.id=v.template_version_id
), grants AS (
    -- Skip only the LEFT JOIN placeholder for an empty object. Empty arrays,
    -- nulls, duplicates and delimiters must never disappear in the aggregate.
    SELECT v.id, coalesce(string_agg(
        CASE WHEN owner IS NULL THEN NULL
             WHEN owner !~ '^[a-f0-9-]{36}$' THEN '!'
             ELSE owner || ':' || coalesce((
                 SELECT string_agg(
                     CASE WHEN claim IN ('datasets','models') THEN claim ELSE '!' END, ',' ORDER BY claim
                 ) FROM jsonb_array_elements_text(items) AS claim
             ), '!')
        END, chr(10) ORDER BY owner), '') AS canonical
    FROM (SELECT id, value FROM variables WHERE name='public_volume_claims' AND NOT sensitive) v
    LEFT JOIN LATERAL jsonb_each(v.value::jsonb) AS entries(owner, items) ON true
    GROUP BY v.id
)
SELECT coalesce(json_agg(json_build_object(
    'name',a.name,'id',a.id,'digest',a.digest,
    'settings',(SELECT json_object_agg(v.name,v.value) FROM variables v WHERE v.id=a.id AND v.public),
    'unexpected',EXISTS(SELECT FROM variables v WHERE v.id=a.id AND NOT v.public
                         AND v.name<>'public_volume_claims' AND v.overridden),
    'grants',encode(sha256(convert_to(g.canonical,'UTF8')),'hex')
)), '[]')
FROM active a JOIN grants g ON g.id=a.id;
ROLLBACK;
"""


def settings():
    profiles = json.loads(SOURCE.read_bytes())
    common = profiles.pop('common')
    if not (profiles.keys() == PROFILES.keys() == TEMPLATES.keys() == R79_ARCHIVES.keys()):
        raise ValueError('workspace template inventory changed')
    for name, overrides in profiles.items():
        if common.keys() & overrides.keys():
            raise ValueError('ambiguous workspace settings')
        values = common | overrides
        catalog = PROFILES[name]
        if (values['available_gpu_count'] != catalog['max_cards']
                or values.get('approved_gpu_type_ids', []) != ([catalog['gpu_type_id']] if catalog['gpu_type_id'] else [])
                or values['default_environment'] not in values['image_catalog']
                or values['image_catalog'].keys() != values['environment_jupyterlab'].keys()):
            raise ValueError('workspace profile does not match the reviewed catalog')
        profiles[name] = values
    return profiles


def grant_digest(permissions):
    if not isinstance(permissions, dict):
        raise ValueError('missing Policy volume grants')
    lines = []
    for owner, claims in sorted(permissions.items()):
        if (str(UUID(owner)) != owner or not isinstance(claims, list) or not claims
                or any(claim not in ('models', 'datasets') for claim in claims)
                or len(set(claims)) != len(claims)):
            raise ValueError('invalid Policy volume grants')
        lines.append(owner + ':' + ','.join(sorted(claims)))
    return sha256('\n'.join(lines).encode()).hexdigest()


def compare(rows, permissions):
    expected = settings()
    grants = grant_digest(permissions)
    if len(rows) != len(expected) or {r['name'] for r in rows} != expected.keys():
        raise ValueError('workspace template pair missing or duplicated')
    for row in rows:
        name = row['name']
        if row['id'] != TEMPLATES[name] or row['digest'] != R79_ARCHIVES[name]:
            raise ValueError('unexpected Coder release')
        if row['grants'] != grants:
            raise ValueError('public volume assignments differ')
        reference = expected[name]
        config = row['settings']
        if row['unexpected'] is not False or not isinstance(config, dict) or config.keys() != reference.keys():
            raise ValueError('unreviewed template setting')
        # Coder stores variable values as strings. Compare structured values
        # independent of object ordering without accepting bool/int coercion.
        for key, value in reference.items():
            actual = config[key] if isinstance(value, str) else json.loads(config[key])
            if json.dumps(actual, sort_keys=True) != json.dumps(value, sort_keys=True):
                raise ValueError('template variable drift: ' + key)


def verify(run):
    rows = json.loads(run(*READ, SQL))
    permissions = json.loads(run(*CLAIMS))
    compare(rows, permissions)
    return len(permissions)
