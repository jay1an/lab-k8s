# 官方 Coder v2.38.7 隔离候选（W3，R6F 修订）

旁路候选定义与联合操作包。**未部署**；没有 DNS/TLS/网关/镜像导入；`render.sh` 也没有 `apply` 模式。

## 1. 统一输入（与 W2/W4 一致）

| 参数 | 值 |
| --- | --- |
| 官方镜像 | `ghcr.io/coder/coder@sha256:16d20b8b…dcc74`（amd64，尚未导入节点） |
| 主站 origin | `https://coder-candidate.lab.internal`（不写 `:443`） |
| 应用 hostname | `*.apps.coder-candidate.lab.internal`（**不带 scheme**，官方二进制要求 hostname） |
| Coder 内部 | `http://coder.lab-coder-official.svc.cluster.local:3000` |
| Coder 兼容标签 | Pod 带 `app=coder`（Runtime 的 NetworkPolicy 选择器） |
| Policy 内部 | `http://lab-policy-internal.lab-policy.svc.cluster.local:8100` |
| Policy 公开（W4 用） | `lab-policy-public.lab-policy.svc.cluster.local:8099` |
| Resources | `http://lab-resources.lab-resources.svc.cluster.local:18710` |
| 门户 | `lab-portal-candidate:8080`，路径 `/lab/` |
| 运行包 | 只读 PVC 挂载到 `/opt/lab/runtime`（`bin/terraform`、`bin/lab-policy-helper`、`providers/`、`terraformrc`、`SHA256SUMS`） |

**Secret 契约**（`coder-secrets`，原生 `secretKeyRef`，不用 `secret://`）：

| key | 用途 |
| --- | --- |
| `postgres-url` | 候选库 PostgreSQL DSN（W1 独立持久库） |
| `policy-provisioner-token` | helper 调内部 `workspaces/admit` 的 provisioner 角色 token |

W2 渲染出的该 token 位于 **lab-policy** 命名空间的 `lab-policy-tokens`；Kubernetes **不能跨 namespace
引用 Secret**，因此 operator 必须把同一个值复制/投影到 `lab-coder-official/coder-secrets`
（或由 W2 在同一 namespace 提供）。W3 不在清单里写跨 namespace 直引。

W2 最终渲染（`deploy/candidate-config` 的 candidate profile）已核对：`LAB_POLICY_CODER_PORT=3000`、
`LAB_POLICY_CODER_NAMESPACE=lab-coder-official`、`LAB_POLICY_CODER_SERVICE=coder`、
`LAB_POLICY_CODER_APP_HOSTNAME=*.apps.coder-candidate.lab.internal`（无 scheme）、
`LAB_POLICY_PROVISIONER_SA=coder`、public `:8099` / internal `:8100`，与本候选一致。

PVC 必须绑定在 `lab-coder-official`：**Kubernetes 不能跨 namespace 挂载 PVC**，
因此运行包和任何 Home 卷都要在该 namespace 或由 W1 的存储服务提供。

## 2. 入口：Caddy 与 443（现场待核对）

统筹已发现普通用户可读的 host 服务名 `lab-portal-gateway.service`，执行
`/etc/lab-portal/caddy run --config /etc/lab-portal/caddy.json`；配置目录普通用户不可读，
**尚未证实 443 的实际路由**。本轮不假设 ingress-nginx，也不读取/修改 Caddy 配置。

联合验收时由 operator 只读核对（不在此执行）：

1. `systemctl cat lab-portal-gateway.service`（确认 ExecStart 与配置路径）
2. `ss -ltnp 'sport = :443'`（确认监听属主就是该 Caddy）
3. 以只读方式检查 `caddy.json` 的 route/host/TLS 段（root 执行，仅记录，不修改）
4. 确认 Caddy 如何到达后端：直连 Pod IP、NodePort 还是反向代理到 Service

候选入口建议（三选一，由统筹确认后再执行）：

- **A（推荐）** 在现有 Caddy 中新增独立 host 路由：`coder-candidate.lab.internal` →
  `coder.lab-coder-official.svc.cluster.local:3000`，并新增
  `*.apps.coder-candidate.lab.internal` 通配路由；TLS 用现场 CA 证书。
- **B** 候选 Service 改 NodePort（需明确端口与节点防火墙），Caddy 转发到 `<node-ip>:<nodePort>`。
- **C** 独立 Caddy 实例 + 独立 443 端口（例如 8443），仅在不能改现有 Caddy 时使用。

三者都必须：保留 WebSocket Upgrade、保留 `Cookie`/`Set-Cookie`、不改官方登录回跳、
不把内部 8100 放进任何外部路由、不新增全通配网络放行。

## 2.1 调度：运行包 PV 在控制节点

W1 的运行包是 **local PV**，nodeAffinity 固定 `lab-control-01`，而该节点带
`node-role.kubernetes.io/control-plane:NoSchedule`。候选 Coder Pod 因此显式容忍该 taint
（`operator: Exists`、`effect: NoSchedule`），**不修改节点 taint**；放置仍由 PV 的 nodeAffinity 决定。

静态组合检查（不 apply）：

```sh
sh deploy/coder-candidate/check-scheduling.sh \
  --candidate /tmp/candidate.yaml \
  --pv deploy/candidate-artifacts/runtime-pvc.yaml
```

它验证：PV claimRef 与 Pod claimName 同名同 namespace、`volumeName` 指向该 PV、卷以只读方式挂在
`/opt/lab/runtime`、helper/terraformrc 路径在挂载点内、PV 固定节点上的 taint 被 Pod 容忍。
当前 W1 的 `runtime-pvc.yaml` 仍叫 `runtime-pack`，而共同约定是 `lab-platform-runtime`；
**W1 改名后**该检查才会完全通过（W3 保留约定默认值，不擅自跟随旧名）。

## 3. 渲染

```sh
cp inputs.example.env /secure/candidate.env    # 核对/替换真实输入
sh render.sh --check-inputs --inputs /secure/candidate.env
sh render.sh --inputs /secure/candidate.env --out /tmp/candidate.yaml
```

`render.sh` 的行为：

- 输入文件**只按数据解析**（不 `source`），未知 key 直接报错；
- 镜像必须 `@sha256:` + 64 位小写十六进制，且拒绝单字符重复的假 digest
  （`--smoke` 仅用于布局预览并打印警告）；
- AccessURL 必须 https、无 userinfo/路径/query/fragment、不写 `:443`；
- wildcard 必须是无 scheme 的 `*.host`；namespace/selector 必须是 DNS label；CIDR 必须是 IPv4；
- policy 内部地址必须是 `:8100`；
- 输入必须带 `CODER_IMAGE_PROVENANCE=source-sha256:<64 hex>`；renderer 要求它与记录的官方
  v2.38.7 源产物 SHA-256 一致，**只“看起来像 digest”不够**；
- `--check-inputs` 除了“结构有效”还会列出仍未解决的部署输入（镜像导入、TLS、运行包、Secret、DB 恢复）。

## 4. 联合操作顺序（operator 执行，全部待批）

前置：

1. `kubectl get ns lab-coder-official` → 必须 NotFound。
2. 运行包 PVC 存在且 **Bound 在 lab-coder-official**，包内 `SHA256SUMS` 校验通过，
   `bin/terraform`、`bin/lab-policy-helper` 可执行，`terraformrc` 的镜像目录是
   `/opt/lab/runtime/providers`。
3. `coder-secrets` 两个 key 存在；候选 PG 已独立持久化并完成恢复核验（**旧库恢复核验前不得启动旧账号**）。
4. Policy 内部 `lab-policy-internal:8100` 可达，provisioner token 有效。
5. 入口方案（A/B/C）已确认，TLS 证书与 DNS 已由现场配置。

部署与验收：见 `docs/reports/W3-R6F.md` §5 的场景表（账号/Home → CPU → 未授权 GPU 拒绝 →
批准整卡 → Pending/Running/停止退账 → 重启 → 跨用户拒绝 → 终端/IDE/SSH 真实验收）。

## 5. 回滚（保留数据）

**不要** `kubectl delete -f candidate.yaml`：清单含 Namespace，会级联删除 Namespace 内的 PVC。

允许删除的对象（精确白名单）：

```sh
kubectl -n lab-coder-official delete deployment/coder
kubectl -n lab-coder-official delete service/coder
kubectl -n lab-coder-official delete networkpolicy/coder
kubectl -n lab-coder-official delete configmap/coder-env
kubectl -n lab-coder-official delete serviceaccount/coder
```

**保留**：Namespace `lab-coder-official`、任何 PVC/PV、Home 目录、数据库、Policy 账本、
准入 webhook、Runtime/Policy/Portal 服务、旧 `lab-coder-pilot`（emptyDir，不重启）。

回滚不关闭 gate、不放开网络、不修改 DNS/TLS/网关；如需撤销入口路由，由 operator 在 Caddy 配置中
单独移除该 host（另行审批）。
