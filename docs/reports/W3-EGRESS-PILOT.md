# W3 工作区公网出站候选（CPU 测试工作区）

| 项目 | 值 |
| --- | --- |
| 源码 | `ccdf58e` |
| 报告 | 本文件 |
| 基线 | 中央 `26f956a` |
| 候选 | `deploy/candidate-artifacts/workspace-egress-pilot/candidate.json` |

## 选择范围

目标：

- owner `0a985f29-705f-46bb-bf6d-caf0e8915d62`
- workspace `bed3deb4-e618-4b2b-86f4-5e4022e4d9aa`
- namespace `coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62`

Pod selector 必须同时匹配：

```text
app=coder-workspace
lab.example/managed-by=lab-runtime
lab.example/workspace-id=bed3deb4-e618-4b2b-86f4-5e4022e4d9aa
lab.example/owner-id=0a985f29-705f-46bb-bf6d-caf0e8915d62
```

另一个工作区、其他 owner 或未受管 Pod 不会匹配。对象名
`lab-egress-pilot-bed3deb4` 唯一，未带 Runtime 的 managed-by 标签，Runtime 不会把它
当作自己的对象清理。

## 规则

- 仅增加 `Egress`，一个 public IPv4 TCP/443 允许项；
- 保持现有 `lab-runtime-default-deny` 和 `lab-runtime-workspace` 的 DNS、Coder、Home、
  同账号规则不变（NetworkPolicy 追加语义）；
- 无 Ingress 规则；
- `ipBlock` 排除 RFC1918、CGNAT/Tailscale、loopback、link-local/metadata、
  documentation、multicast、reserved，以及显式 `10.244.0.0/16`、
  `10.96.0.0/12`、`192.168.1.205/32`、`169.254.169.254/32`；
- IPv6 不进入此 IPv4 规则，现有 default-deny 保持 IPv6 隔离。

渲染器拒绝空/非 UUID owner/workspace、与 owner 不一致的 namespace、不是试点目标的
workspace，以及 `0.0.0.0/0` 排除等导致无公网目的地的输入。

## 命令

```sh
python3 render_egress.py \
  --owner-id 0a985f29-705f-46bb-bf6d-caf0e8915d62 \
  --workspace-id bed3deb4-e618-4b2b-86f4-5e4022e4d9aa \
  --namespace coder-u-0a985f29-705f-46bb-bf6d-caf0e8915d62 \
  --write candidate.json
python3 test_render_egress.py
kubectl apply --dry-run=server -f candidate.json
kubectl apply -f candidate.json
kubectl delete -f candidate.json --ignore-not-found
```

## 验证

```text
python3 test_render_egress.py
PASS: exact workspace selector; HTTPS 443; public excludes
      no ingress; other workspace/owner not selected; invalid inputs rejected
```

未执行 `kubectl`/集群 apply；实际 namespace、Pod 标签、Calico/NAT、IPv6 隔离和
公网 443 必须由统筹现场读回和验收。入口规则/现网对象未被修改。
