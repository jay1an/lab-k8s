# W3 第六轮修订报告：候选接线一致性与可执行验证

状态（2026-11-14）：**修复完成；官方二进制实测接受候选 wildcard；仍未部署、未改 DNS/TLS/网关、未导入镜像。**

| 项目 | 值 |
| --- | --- |
| 基线 | `coordination-round6-review-v1`（`b6fc8e2`） |
| 分支 | `worker/w3-round6-fixes` |
| 工作目录 | `/home/jay1an/coder/worktrees/w3-round6-fixes` |
| 范围 | `deploy/coder-candidate/`、`deploy/lab-runtime/`、`deploy/coder-pilot/workspace/`、`docs/reports/W3-R6F.md` |
| 未改 | W1/W2/W4 目录、共享契约、Runtime Go 逻辑（仅部署参数） |

## 1. 逐条关闭统筹 R6 的 W3 失败项

| # | 统筹证据 | 修复 |
| --- | --- | --- |
| 1 | 官方二进制报 `hostname pattern must not contain a scheme` | wildcard 改为无 scheme 的 `*.apps.coder-candidate.lab.internal`，ConfigMap 键名改为 `CODER_WILDCARD_HOSTNAME` 以减少误用；renderer 拒绝任何带 scheme/端口/path 的 wildcard |
| 2 | renderer 接受 `@sha256:xyz`；输入被当 shell source 执行 | 重写 renderer：输入只按数据解析（`awk` 取值，不 `source`），未知 key 直接失败；digest 必须 64 位小写十六进制、且拒绝单字符重复的假 digest（`--smoke` 仅布局预览并打印警告） |
| 3 | 新 Coder 只有 `app.kubernetes.io/name=coder`，与 Runtime 的 `app=coder` 不匹配 | Deployment/Service/NetworkPolicy 全部加 `app: coder`；Pod 模板与 Service selector 同时含两个标签 |
| 4 | 缺 helper URL/令牌 Secret 键契约；Policy 仍投影 8080 | ConfigMap 增加 `LAB_POLICY_INTERNAL_URL`（`lab-policy-internal:8100`）；Secret 契约固定为 `coder-secrets` 的 `postgres-url`、`policy-provisioner-token`（原生 `secretKeyRef`，不用 `secret://`）；Runtime 部署参数改为 `http://lab-policy-internal.lab-policy.svc.cluster.local:8100` |
| 5 | 回滚 `kubectl delete -f` 含 Namespace 会级联删除 PVC | README 改为**精确对象白名单**（deployment/service/networkpolicy/configmap/serviceaccount），保留 Namespace、PVC/PV、Home、数据库、账本、准入；并写明 PVC 不能跨 namespace 挂载 |
| 6 | 6 对象渲染被当成平台就绪 | `--check-inputs` 明确列出仍未解决的部署输入（镜像导入、TLS、运行包、Secret、DB 恢复）；报告不再把渲染成功当候选可用 |

## 2. 统一输入（与 W2/W4 一致）

| 参数 | 值 |
| --- | --- |
| 官方镜像 | `ghcr.io/coder/coder@sha256:16d20b8b…dcc74`（amd64；**尚未导入节点**） |
| 主站 origin | `https://coder-candidate.lab.internal`（不写 `:443`） |
| 应用 hostname | `*.apps.coder-candidate.lab.internal`（无 scheme） |
| Coder 内部 | `http://coder.lab-coder-official.svc.cluster.local:3000` |
| Coder 标签 | Pod/Service `app=coder` + `app.kubernetes.io/name=coder` |
| Policy 公开 | `lab-policy-public.lab-policy.svc.cluster.local:8099`（W4 用） |
| Policy 内部 | `http://lab-policy-internal.lab-policy.svc.cluster.local:8100`（不进外部路由） |
| Resources | `http://lab-resources.lab-resources.svc.cluster.local:18710` |
| 门户 | `lab-portal-candidate:8080`，`/lab/` |
| 运行包 | 只读 PVC `/opt/lab/runtime`：`bin/terraform`、`bin/lab-policy-helper`、`providers/`、`terraformrc`、`SHA256SUMS` |
| helper 环境 | `LAB_POLICY_INTERNAL_URL` + `LAB_POLICY_PROVISIONER_TOKEN`（Secret 引用） |

Runtime 的 NetworkPolicy 现按 `lab-policy` **namespace + :8100** 放通（不再依赖 pod 标签），
Coder 出站仍按 `lab-coder-official` + `app=coder` 选择，ServicePort 由 W2 投影为 3000。

## 3. 实际执行的检查与退出码

```text
services/lab-runtime: go vet + gofmt + go test        ok（exit 0）
services/lab-policy:  go vet + go test                ok（exit 0）
terraform fmt -check                                  pass
terraform validate                                    Success!
terraform test（5 个 mock plan）                       Success! 5 passed, 0 failed
check-gate.sh                                         gate wiring check passed
kubectl kustomize deploy/lab-runtime                  16 objects
kubectl kustomize deploy/coder-candidate              6 objects（原始占位输入）
render.sh --inputs inputs.example.env                 6 objects（exit 0）
```

### 3.1 五个 mock plan（`deploy/coder-pilot/workspace/tests/gate.tftest.hcl`）

| run | 断言 |
| --- | --- |
| `fresh_start_admits_and_labels_the_pod` | gate 被调用 1 次；Pod 标签含 build-id/reservation-id/spec-revision；namespace 来自 gate |
| `restart_calls_the_gate_again` | 重启同样调用 gate |
| `update_uses_a_new_spec_revision` | 更新投影新 revision |
| `stop_does_not_call_the_gate` | 停止不调用 gate、不 plan 工作负载 |
| `delete_does_not_call_the_gate` | 删除不依赖 Lab API |

mock 了 coder/kubernetes/external 三个 provider，数据源用 `mock_data` + `override_data`，
完全离线，不连 Coder 或集群。

### 3.2 Renderer 负例（12/12 拒绝）

malformed digest、单字符重复 digest、带 scheme 的 wildcard、带端口的 wildcard、URL 带路径、
URL 带 `:443`、URL 带 userinfo、非法 namespace、非法 CIDR、policy 端口不是 8100、`REPLACE` 占位、
无 digest 的 tag 镜像——全部 exit≠0；合法基线与 `--smoke` 分别通过/带警告渲染。

### 3.3 官方二进制实测（关键证据）

使用固定官方二进制 `server/coder-2.38.7/binaries/coder`（`v2.38.7+2a7bf82`）：

```text
# 带 scheme 的 wildcard（预期拒绝）
parse "Wildcard Access URL": hostname pattern must not contain a scheme:
  "https://*.apps.coder-candidate.lab.internal"

# 候选实际值（无 scheme，预期接受）
Started HTTP listener at http://127.0.0.1:39772
WARN: The access URL https://coder-candidate.lab.internal could not be resolved ...
（随后因 --postgres-url 指向不可达地址而继续等待，被 timeout 终止：exit 124）
```

即：候选输入通过官方解析，旧错误消失；PostgreSQL 不可达时的等待属预期（现场由 W1 的持久库提供）。

### 3.4 统筹探针状态（如实记录）

`scripts/review/r6-candidate-probes.py --repo <worktree> --section coder` 在
`W3-official-Coder-accepts-wildcard-input` 处 **抛 TimeoutExpired（30s）**：该用例期望进程快速退出，
而现在 wildcard 合法、Coder 正常启动并等待数据库，属于用例的等待模型与新行为不匹配，不是候选失败。
其余 4 项在手工等价检查中均通过（render exit 0、拒绝 `sha256:xyz`、`app: coder` 标签、ConfigMap 含
`LAB_POLICY_INTERNAL_URL`）。建议统筹把该用例改为“短超时 + 检查输出不含 scheme 错误”。

## 4. 入口：Caddy / 443（现场待核对，未执行）

统筹已读到 host 服务 `lab-portal-gateway.service` 执行
`/etc/lab-portal/caddy run --config /etc/lab-portal/caddy.json`，配置目录普通用户不可读。
本轮**不读取、不修改**，也不假设 ingress-nginx。联合验收时需只读核对：

1. `systemctl cat lab-portal-gateway.service`（确认 ExecStart/配置路径）；
2. `ss -ltnp 'sport = :443'`（确认监听属主是否即该 Caddy）；
3. root 只读检查 `caddy.json` 的 host/route/TLS 段（只记录，不改）；
4. 确认 Caddy 到后端的路径：Pod IP / NodePort / Service。

候选入口选项（由统筹确认后执行）：**A** 现有 Caddy 新增
`coder-candidate.lab.internal` → `coder.lab-coder-official.svc:3000` 与
`*.apps.coder-candidate.lab.internal` 通配路由；**B** 候选 Service 改 NodePort 后由 Caddy 转发；
**C** 独立 Caddy + 独立端口。三者都必须保留 WebSocket Upgrade、Cookie、官方登录回跳，
不把内部 8100 放入外部路由，不新增全通配网络放行。

## 5. 联合操作包与回滚

完整步骤、前置检查、成功证据、停止条件见 `deploy/coder-candidate/README.md`。
回滚只删除精确白名单对象：

```sh
kubectl -n lab-coder-official delete deployment/coder
kubectl -n lab-coder-official delete service/coder
kubectl -n lab-coder-official delete networkpolicy/coder
kubectl -n lab-coder-official delete configmap/coder-env
kubectl -n lab-coder-official delete serviceaccount/coder
```

保留 Namespace、PVC/PV、Home、数据库、账本、准入；不关闭 gate、不放开网络、不重启旧 emptyDir Pod。

## 6. 未执行（边界）

集群 apply / server dry-run、镜像导入与 pull 校验、DNS/TLS/CA/Caddy 配置、候选启动与真实 PG 恢复、
终端/Jupyter/VS Code/SSH/端口预览真实验收、真实工作区与账本核对——全部未执行。

## 7. 待统筹/W1/W2/W4

- **统筹**：调整上述探针的超时判定；确认 Caddy/443 入口方案（A/B/C）。
- **W1**：镜像导入 + digest 复核；运行包 PVC 在 `lab-coder-official` 内 Bound，含 helper/terraform/
  providers、可执行位、`terraformrc` 指向 `/opt/lab/runtime/providers`；独立持久 PG。
- **W2**：投影 `coder.service_port=3000`、`coder.namespace=lab-coder-official`；公开 Policy 用
  `lab-policy-public:8099`，内部 8100 不外露。
- **W4**：`VITE_CODER_ACCESS_URL`/`VITE_CODER_APP_HOSTNAME` 取 §2 同值；`handoff` 文案保持
  “前往 Coder 连接”。
