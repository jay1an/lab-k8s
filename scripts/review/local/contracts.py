"""Exercise actual HTTP responses, the OpenAPI schema and the portal's LiveApi."""
import json
from pathlib import Path
import subprocess

from jsonschema import Draft202012Validator, FormatChecker

from . import sources
from .isolated import ROOT, environment
from .services import PORTAL, Stack, get


def save(stack, name, value):
    (stack.output / name).write_text(json.dumps(value, indent=2) + '\n')


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def client_env(stack):
    return dict(environment(), LAB_PORTAL_LIVE_BASE=stack.base, LAB_PORTAL_LIVE_JOINT_BASE=stack.base,
                LAB_PORTAL_LIVE_ACCESS_URL=stack.coder_url, LAB_PORTAL_LIVE_APP_HOSTNAME=stack.app_hostname,
                LAB_PORTAL_LIVE_MEMBER_TOKEN=sources.SESSION, LAB_PORTAL_LIVE_ADMIN_TOKEN=sources.ADMIN_SESSION,
                LAB_PORTAL_LIVE_ADVANCED_TOKEN=sources.ADVANCED_SESSION,
                LAB_PORTAL_LIVE_OTHER_WORKSPACE=sources.FOREIGN_WS,
                LAB_PORTAL_LIVE_STOPPED_WORKSPACE=sources.STOPPED_WS)


def portal_suite(stack, stage, filename, minimum):
    report = stack.output / (stage + '.json')
    log = report.with_suffix('.log')
    command = ['node_modules/.bin/vitest', 'run', 'src/tests/' + filename + '.integration.test.ts',
               '--reporter=default', '--reporter=json', '--outputFile.json=' + str(report)]
    with log.open('w') as stream:
        outcome = subprocess.run(command, cwd=PORTAL, env=client_env(stack), stdout=stream,
                                 stderr=subprocess.STDOUT, timeout=90)
    require(not outcome.returncode and report.is_file(), f'{stage} failed, see {log}')
    data = json.loads(report.read_text())
    count = data['numPassedTests']
    require(data['success'] and count == data['numTotalTests'] and count >= minimum,
            f'{stage} incomplete, see {log}')
    print(f'PASS {stage} ({count} tests)', flush=True)
    return count


def bundle(stack):
    dest = stack.output / 'live-api.mjs'
    subprocess.run(['node_modules/.bin/esbuild', Path(__file__).with_name('read-client.ts'), '--bundle',
                    '--platform=node', '--format=esm', '--log-level=warning', '--outfile=' + str(dest)],
                   cwd=PORTAL, env=environment(), check=True, timeout=60)
    return dest


def verify_reader(stack, bundle_path):
    subprocess.run(['node', bundle_path, stack.base, sources.WS], env=client_env(stack),
                   cwd=PORTAL, check=True, timeout=30)


def responses(stack):
    contract = json.loads((ROOT / 'contracts/portal-resources-access.v1.2.openapi.json').read_text())
    samples = {}
    for name, path, status, schema in [
        ('resources', '/resources/snapshot', 200, 'ResourceSnapshot'),
        ('workspaces', '/workspaces', 200, 'WorkspaceList'),
        ('connections', f'/workspaces/{sources.WS}/connections', 200, 'WorkspaceConnections'),
        ('foreign_owner', f'/workspaces/{sources.FOREIGN_WS}/connections', 404, None),
        ('invalid_cursor', '/workspaces?cursor=invalid-cursor', 400, None),
    ]:
        actual, body = get(stack.base + path, sources.SESSION)
        save(stack, name + '.json', body)
        require(actual == status, f'{name} expected HTTP {status} got {actual}')
        if schema:
            doc = {'components': contract['components'], '$ref': '#/components/schemas/' + schema}
            Draft202012Validator(doc, format_checker=FormatChecker()).validate(body)
        samples[name] = body
    require(get(stack.base + '/resources/snapshot')[0] == 401, 'anonymous resources')
    summary = samples['resources']['summary']
    states = samples['resources']['sources']
    require(summary['physical_gpu_count'] == 2 and summary['allocated']['gpu_cards'] == 1
            and summary['usage']['cpu_millis'] == 125, 'unexpected resources or GPU allocation')
    require(len(states) == 4 and all(row['status'] == 'fresh' and row['observed_at'] and
            row['fresh_until'] for row in states.values()), 'expected four fresh sources')


def change_sources(stack):
    internal = stack.resources + '/internal/v1/resources/snapshot'
    status, snapshot = get(internal, sources.READ_TOKEN, internal=True)
    save(stack, 'actual-w1.json', snapshot)
    require(status == 200 and snapshot['sources']['gpu_telemetry']['status'] == 'fresh', 'GPU source missing')
    sources.STATE['cpu'] = '123456789n'
    status, snapshot = get(internal, sources.READ_TOKEN, internal=True)
    require(status == 200 and snapshot['nodes'][0]['usage']['cpu_millis'] == 124, 'CPU rounding error')
    sources.STATE['workspace'] = 'stopped'
    status, body = get(stack.base + f'/workspaces/{sources.WS}/connections', sources.SESSION)
    require(status == 200 and body['workspace_status'] == 'stopped' and body['items']
            and all(link['status'] != 'ready' for link in body['items']), 'stopped workspace still ready')
    sources.STATE['telemetry'] = False
    status, body = get(stack.base + '/resources/snapshot', sources.SESSION)
    save(stack, 'degraded.json', body)
    require(status == 200 and body['sources']['gpu_telemetry']['status'] == 'unavailable',
            'failed GPU measurement not reflected in the portal')


def exercise(stack: Stack, portal_tests: bool):
    results = {}
    try:
        responses(stack)
        entry = bundle(stack)
        verify_reader(stack, entry)
        if portal_tests:
            results['approval'] = portal_suite(stack, 'portal-v11', 'live-api', 9)
            results['resources'] = portal_suite(stack, 'portal-v12-healthy', 'live-resources', 8)
        change_sources(stack)
        verify_reader(stack, entry)
        sources.STATE['workspace'] = 'running'
        if portal_tests:
            results['partial'] = portal_suite(stack, 'portal-v12-degraded', 'live-resources', 8)
        save(stack, 'results.json', {'schema': True, 'client': True, 'telemetry_outage': True, 'tests': results})
        print('PASS Resources, Policy, portal client, owner scopes and partial-source responses', flush=True)
    finally:
        sources.STATE.update(telemetry=True, cpu='125000000n', workspace='running')
