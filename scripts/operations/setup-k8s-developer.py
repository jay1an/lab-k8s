#!/usr/bin/env python3
"""为已有 Linux 开发账号配置独立 kubectl 身份。需要控制节点管理员通过 sudo 执行。"""
import argparse
import base64
import json
import os
import pathlib
import pwd
import subprocess
import tempfile


def run(argv, **kwargs):
    return subprocess.run(argv, check=True, capture_output=True, **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username')
    parser.add_argument('--admin-user', default=os.environ.get('SUDO_USER', 'jay1an'))
    parser.add_argument('--validity-hours', type=int, default=78840, help='约9年；不能视为永久证书')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error('请通过 sudo 执行')
    account = pwd.getpwnam(args.username)
    admin = pwd.getpwnam(args.admin_user)
    if account.pw_uid < 1000 or account.pw_uid == admin.pw_uid:
        parser.error('目标必须是不同于管理员的普通开发账号')
    if not args.username.replace('-', '').replace('_', '').isalnum():
        parser.error('用户名含不支持的字符')
    if not 1 <= args.validity_hours <= 78840:
        parser.error('证书有效时数必须在1到78840之间')
    namespace = 'lab-dev-' + args.username
    admin_cmd = ['runuser', '-u', admin.pw_name, '--', 'kubectl', '--request-timeout=15s']
    user_cmd = ['runuser', '-u', account.pw_name, '--']
    server = run(admin_cmd + ['config', 'view', '--minify', '-o', 'jsonpath={.clusters[0].cluster.server}']).stdout.decode()
    if not server.startswith('https://'):
        raise RuntimeError('管理员 API 地址必须为 HTTPS')
    config_path = pathlib.Path(account.pw_dir) / '.kube' / 'config'
    created = False
    if not config_path.exists():
        with tempfile.NamedTemporaryFile(prefix='lab-developer-', suffix='.kubeconfig') as temp:
            generated = run(['kubeadm', 'kubeconfig', 'user', '--client-name=' + args.username, '--validity-period=' + str(args.validity_hours) + 'h']).stdout
            temp.write(generated)
            temp.flush()
            base = ['kubectl', '--kubeconfig=' + temp.name]
            cluster = run(base + ['config', 'view', '--minify', '-o', 'jsonpath={.contexts[0].context.cluster}']).stdout.decode()
            run(base + ['config', 'set-cluster', cluster, '--server=' + server])
            run(base + ['config', 'set-context', '--current', '--namespace=' + namespace])
            temp.seek(0)
            contents = temp.read()
            writer = r'''
import os,pathlib,sys
p=pathlib.Path.home()/'.kube';p.mkdir(mode=0o700,exist_ok=True)
p.chmod(0o700)
fd=os.open(str(p/'config'),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'wb') as f:f.write(sys.stdin.buffer.read())
'''
            run(user_cmd + ['python3', '-c', writer], input=contents)
            created = True
    actual = json.loads(run(user_cmd + ['kubectl', 'config', 'view', '--minify', '--raw', '-o', 'json']).stdout)
    cert = base64.b64decode(actual['users'][0]['user']['client-certificate-data'])
    info = run(['openssl', 'x509', '-noout', '-subject', '-enddate'], input=cert).stdout.decode()
    if ('CN = ' + args.username) not in info and ('CN=' + args.username) not in info:
        raise RuntimeError('现有 kubeconfig 证书身份与目标用户不符；已保留原文件')
    identity = json.loads(run(user_cmd + ['kubectl', '--request-timeout=15s', 'auth', 'whoami', '-o', 'json']).stdout)
    if identity['status']['userInfo']['username'] != args.username:
        raise RuntimeError('API 实际认证身份与目标用户不符')
    objects = [
        {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': namespace, 'labels': {'pod-security.kubernetes.io/enforce': 'restricted'}}},
        {'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'ClusterRoleBinding', 'metadata': {'name': args.username + '-view'}, 'subjects': [{'kind': 'User', 'name': args.username, 'apiGroup': 'rbac.authorization.k8s.io'}], 'roleRef': {'kind': 'ClusterRole', 'name': 'view', 'apiGroup': 'rbac.authorization.k8s.io'}},
        {'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'ClusterRole', 'metadata': {'name': 'lab-developer-infrastructure-view'}, 'rules': [{'apiGroups': [''], 'resources': ['nodes', 'namespaces', 'persistentvolumes'], 'verbs': ['get', 'list', 'watch']}, {'apiGroups': ['storage.k8s.io'], 'resources': ['storageclasses'], 'verbs': ['get', 'list', 'watch']}]},
        {'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'ClusterRoleBinding', 'metadata': {'name': args.username + '-infrastructure-view'}, 'subjects': [{'kind': 'User', 'name': args.username, 'apiGroup': 'rbac.authorization.k8s.io'}], 'roleRef': {'kind': 'ClusterRole', 'name': 'lab-developer-infrastructure-view', 'apiGroup': 'rbac.authorization.k8s.io'}},
        {'apiVersion': 'rbac.authorization.k8s.io/v1', 'kind': 'RoleBinding', 'metadata': {'name': args.username + '-dev', 'namespace': namespace}, 'subjects': [{'kind': 'User', 'name': args.username, 'apiGroup': 'rbac.authorization.k8s.io'}], 'roleRef': {'kind': 'ClusterRole', 'name': 'edit', 'apiGroup': 'rbac.authorization.k8s.io'}},
        {'apiVersion': 'v1', 'kind': 'ResourceQuota', 'metadata': {'name': 'development-budget', 'namespace': namespace}, 'spec': {'hard': {'requests.cpu': '4', 'requests.memory': '8Gi', 'limits.cpu': '8', 'limits.memory': '16Gi', 'requests.nvidia.com/gpu': '0', 'pods': '10'}}},
    ]
    payload = json.dumps({'apiVersion': 'v1', 'kind': 'List', 'items': objects}).encode()
    run(admin_cmd + ['apply', '--dry-run=client', '-f', '-'], input=payload)
    # Namespace must exist before server-side validation of namespaced objects.
    run(admin_cmd + ['apply', '-f', '-'], input=json.dumps(objects[0]).encode())
    run(admin_cmd + ['apply', '--dry-run=server', '-f', '-'], input=payload)
    run(admin_cmd + ['apply', '-f', '-'], input=payload)
    checks = [(['get', 'nodes'], True), (['get', 'pods', '--all-namespaces'], True), (['create', 'deployments', '-n', namespace], True), (['patch', 'deployments', '-n', 'lab-portal-candidate'], False), (['get', 'secrets', '-n', 'lab-policy'], False), (['create', 'clusterrolebindings'], False)]
    verified = []
    for query, expected in checks:
        answer = subprocess.run(user_cmd + ['kubectl', '--request-timeout=15s', 'auth', 'can-i', *query], capture_output=True, text=True)
        allowed = answer.stdout.strip() == 'yes'
        if allowed != expected:
            raise RuntimeError('权限验证结果不符: ' + ' '.join(query))
        verified.append({'operation': ' '.join(query), 'allowed': allowed})
    print(json.dumps({'user': args.username, 'namespace': namespace, 'kubeconfig_created': created, 'certificate': info.strip(), 'checks': verified}, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
