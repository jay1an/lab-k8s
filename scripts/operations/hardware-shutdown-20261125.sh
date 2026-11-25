#!/usr/bin/env bash
set -euo pipefail
export NO_PROXY="${NO_PROXY:+$NO_PROXY,}lab-k8s-api"
export no_proxy="$NO_PROXY"
cd /home/jay1an/coder/development

python3 - <<'PY'
import json,subprocess
def get(*args):
    return json.loads(subprocess.check_output(['kubectl','--request-timeout=10s',*args,'-o','json']))['items']
nodes=get('get','nodes')
assert {n['metadata']['name'] for n in nodes}=={'lab-control-01','lab-t4-01','lab-t4-02'},'节点集合变化，请重新核对'
pods=get('get','pods','-A')
active=[p['metadata']['namespace']+'/'+p['metadata']['name'] for p in pods if p['metadata']['namespace'].startswith('coder-u-') and p.get('status',{}).get('phase') not in ('Succeeded','Failed')]
assert not active,'请先在 Coder 停止工作区，再运行本入口：'+', '.join(active)
controllers=get('get','deployments,statefulsets','-A')
active=[x['metadata']['namespace']+'/'+x['metadata']['name'] for x in controllers if x['metadata']['namespace'].startswith('coder-u-') and not x['metadata'].get('deletionTimestamp') and x['spec'].get('replicas',1)>0]
assert not active,'工作区控制器仍要求运行，请先通过 Coder 停止：'+', '.join(active)
vols=get('-n','longhorn-system','get','volumes.longhorn.io')
assert all(v.get('status',{}).get('state')=='detached' and not v.get('status',{}).get('restoreRequired') and not v.get('status',{}).get('currentNodeID') and not v.get('status',{}).get('pendingNodeID') and not v.get('spec',{}).get('nodeID') for v in vols),'仍有附着、恢复中或状态未确认的 Longhorn 卷'
backups=get('-n','longhorn-system','get','backups.longhorn.io')
assert all(b.get('status',{}).get('state','').lower() in ('completed','error') for b in backups),'仍有运行中或状态未确认的备份'
print('停机预检通过：无活动工作区，Longhorn 卷已卸载，无进行中的备份/恢复。',flush=True)
PY

if [[ "${1:-}" != '--execute' ]]; then
  echo '仅检查；执行关机请加 --execute。'
  exit 0
fi

mkdir -p target/hardware-shutdown-20261125
exec > >(tee -a target/hardware-shutdown-20261125/execution.log) 2>&1
date -Is
kubectl --request-timeout=10s cordon lab-t4-01 lab-t4-02

# 延迟五秒关机，使 SSH 能先返回执行结果；每台离线后才继续。
remote_cmd="sudo sh -c 'set -eu; systemctl stop kubelet; crictl stop --all --timeout 120; systemctl stop containerd; sync; systemd-run --unit=lab-hardware-poweroff --on-active=5s /usr/bin/systemctl poweroff'"
for node_ip in 192.168.1.210 192.168.1.211; do
  echo "正在关闭计算节点 $node_ip；请在提示时输入 SSH/sudo 密码。"
  ssh -t -o ConnectTimeout=10 "jay1an@$node_ip" "$remote_cmd"
  python3 - "$node_ip" <<'PY'
import socket,sys,time
host=sys.argv[1]
deadline=time.monotonic()+60
failures=0
while time.monotonic()<deadline:
    time.sleep(3)
    try:
        with socket.create_connection((host,22),timeout=2):pass
        failures=0
    except OSError:
        failures+=1
        if failures>=2:
            print(host+': 已提交关机，SSH 已离线；拆机前请现场确认电源灯。',flush=True)
            break
else:
    raise SystemExit('节点仍可连接，中止后续关机，请现场检查。')
PY
done

echo '两台计算节点已提交关机并离线。现在关闭控制节点，当前连接将断开。'
sudo sh -c 'set -eu; systemctl stop lab-storage-runner lab-storage-executor lab-storage-internal-tunnel; systemctl stop kubelet; crictl stop --all --timeout 120; systemctl stop containerd; sync; systemd-run --unit=lab-hardware-poweroff --on-active=10s /usr/bin/systemctl poweroff'
echo '控制节点已安排十秒后关机；请现场确认三台电源灯后开始硬件操作。'
sync
