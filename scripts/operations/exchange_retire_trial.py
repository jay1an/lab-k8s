"""Test the merged Cloud retirement journal against a disposable, single-replica DAV."""
import base64
import json
import sys
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exchange_offboard_trial as trial
from exchange_lifecycle import BINDING, check, cmd, get, remove
from exchange_trial_web import support


def exercise(pod, service, claim):
    with ExitStack() as stack:
        row, peer, occ, mid, probe = trial.cloud(stack, service.workdir, pod, service)
        name = 'exchange-dav-' + BINDING['storage_id']
        auth = 'exchange-dav-auth-' + BINDING['storage_id']
        dep_uid = get('deployment', name)['metadata']['uid']
        secret_uid = get('secret', auth)['metadata']['uid']
        handle = get('pvc', claim['name'])['spec']['volumeName']
        check(probe() == 404, 'fresh DAV proof path')
        check(trial.nc.request(row, 'PUT', row['path']+'proof.bin', data=b'trial').status_code == 201
              and probe() == 200, 'initial credential')
        print('PASS real mount and original credential')

        def pinned():
            current = get('pvc', claim['name'])
            check(current['metadata']['uid'] == claim['uid'] and
                  current['spec']['volumeName'] == handle, 'changed claim')

        def secret():
            obj = get('secret', auth)
            check(obj['metadata']['uid'] == secret_uid, 'changed Secret')
            return obj, json.loads(base64.b64decode(obj['data']['auth.json']))

        class Adapters(support.LocalServiceAdapters):
            deletes = 0

            def publish_disabled(self, data, *, timeout):
                pinned()
                obj, old = secret()
                if old == data:
                    return
                check(old['enabled'] and not data['enabled'] and
                      old['generation'] + 1 == data['generation'] and
                      all(old[k] == data[k] for k in ('storage_id', 'nc_uid')), 'changed auth')
                patch = [dict(op='test', path='/metadata/resourceVersion', value=obj['metadata']['resourceVersion']),
                         dict(op='replace', path='/data/auth.json',
                              value=base64.b64encode(json.dumps(data).encode()).decode())]
                cmd('patch', 'secret', auth, '--type=json', '--patch-file=/dev/stdin',
                    data=json.dumps(patch).encode())

            def confirm_disabled(self, expected_auth, old_credential, *, timeout):
                dep = get('deployment', name)
                current = get('pod', pod['metadata']['name'])
                check(dep['metadata']['uid'] == dep_uid and dep['spec']['replicas'] == 1 and
                      current['metadata']['uid'] == pod['metadata']['uid'] and
                      old_credential['password'] == service.password, 'changed replica or password')
                status = probe()
                if status == 401:
                    print('PASS old credential denied, ready replicas', dep['status'].get('readyReplicas'))
                return dict(secret_auth=secret()[1], desired_replicas=dep['spec']['replicas'],
                            ready_replicas=dep['status'].get('readyReplicas'), old_credential_statuses=[status])

            def confirm_account_disabled(self, user, *, timeout):
                check(user == row['user'], 'different account')
                old = trial.nc.request(row, 'GET', row['path']+'proof.bin').status_code
                other = trial.nc.request(peer, 'PROPFIND', peer['root'], headers={'Depth':'0'}).status_code
                return dict(disabled=old == 401, old_session_statuses=[old], other_session_status=other)

            def retire_dav(self, grant, *, timeout):
                pinned()
                check(grant['pvc_uid'] == claim['uid'] and grant['volume_handle'] == handle
                      and probe() == 401, 'retirement scope')
                self.deletes += 1
                remove('deployment', name, dep_uid)
                cmd('wait', '--for=delete', 'pod/'+pod['metadata']['name'], '--timeout=90s')
                remove('secret', auth, secret_uid)
                print('Simulating lost retirement receipt')
                raise TimeoutError('lost receipt')

            def confirm_dav_retired(self, grant, *, timeout):
                pinned()
                def exists(kind, key):
                    return bool(cmd('get', kind, key, '--ignore-not-found', '-o', 'name'))
                pods = json.loads(cmd('get', 'pods', '-o', 'json'))['items']
                holders = sum(any(v.get('persistentVolumeClaim', {}).get('claimName') == claim['name']
                                  for v in p['spec']['volumes']) for p in pods)
                return dict(deployment_present=exists('deployment', name),
                            service_present=exists('service', name),
                            auth_secret_present=exists('secret', auth), pods_holding_claim=holders)

        adapter = Adapters(service, occ=occ)
        for attempt in range(2):
            result = support.revoke.revoke(service.state, 1, mid, adapter, support.ctl,
                                          full_account=True, timeout=160, poll=2, delays=(1,),
                                          purge_old_credentials=True)
            check(result['phase'] == 'complete' and adapter.deletes == 1, 'duplicate deletion')
            print('PASS completed after lost receipt' if not attempt else 'PASS completed replay')
        check(not support.nc.verify_mount(occ, service.state)['mount_present'], 'mount still present')
        trial.nc.visible(peer, False)
        print('PASS merged retirement, peer unaffected and claim retained')


if __name__ == '__main__':
    trial.pair.main(exercise, rotatable=True)
