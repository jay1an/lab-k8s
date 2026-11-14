# W3 第六轮联合修订报告：调度容忍与输入语义

状态（2026-11-14）：**W3 侧检查 5/5 通过；W1 的 3 项跨 owner 仍阻塞（运行包/PVC 命名）。未部署。**

| 项目 | 值 |
| --- | --- |
| 基线 | `coordination-round6-joint-review-v1`（`7ebe39a`） |
| 分支 | `worker/w3-round6-joint` |
| 工作目录 | `/home/jay1an/coder/worktrees/w3-round6-joint` |
| 修改 | `deploy/coder-candidate/{deployment.yaml,render.sh,inputs.example.env,README.md}`、新增 `check-scheduling.sh` |
| 新增 | `docs/reports/W3-R6J.md` |

## 1. 控制节点调度（本轮核心修复）

现场只读事实：`lab-control-01` 带 `node-role.kubernetes.io/control-plane:NoSchedule`，两台 T4 无 taint；
W1 运行包是 **local PV**，nodeAffinity 固定 `lab-control-01`。原候选 Pod 没有容忍 → 无法在卷所在节点调度。

修复：

```yaml
tolerations:
  - key: node-role.kubernetes.io/control-plane
    operator: Exists
    effect: NoSchedule
```

- **未修改任何节点 taint**；放置仍由 PV 的 nodeAffinity 决定，容忍只解除调度阻塞。
- 新增 `deploy/coder-candidate/check-scheduling.sh`（纯静态、不连集群）验证：
  PV claimRef ↔ PVC 名称、PVC `volumeName` ↔ PV 名称、Pod claimName ↔ PVC、
  只读挂载与 `/opt/lab/runtime` 路径、helper/terraformrc 位于挂载点、PV 固定节点的 taint 被容忍。

实测：

```text
# 用 W1 当前 PVC 名（runtime-pack）
FAIL: pod mounts claim 'lab-platform-runtime' but W1 PVC is 'runtime-pack'

# 用共同约定名（lab-platform-runtime）
scheduling contract OK
  PV lab-runtime-pack pinned to ['lab-control-01']
  claim lab-coder-official/lab-platform-runtime mounted readOnly at /opt/lab/runtime
  control-plane toleration: True
```

**W1 待办**：`deploy/candidate-artifacts/runtime-pvc.yaml` 的 PV claimRef 与 PVC 名称仍为
`runtime-pack`，需改为共同约定 `lab-platform-runtime`；W3 保留约定默认值，不跟随旧名。

## 2. Renderer 输入语义加严

| 问题 | 修复 |
| --- | --- |
| `999.0.0.179/32` 被接受 | 逐段校验 IPv4：每段 `0–255`、无前导零、prefix `0–32` |
| `:81000` 被 `*:8100*` 误匹配 | 解析 URL 后要求 host 端口**恰好** `:8100`；拒绝 path/query/fragment/userinfo |
| 重复 key 冲突 | 同一 key 出现两次且值不同 → 拒绝（相同值允许） |
| digest 仅看 64 位形状 | 新增必填 `CODER_IMAGE_PROVENANCE=source-sha256:<64 hex>`；deploy 模式要求等于记录的官方 v2.38.7 源产物 SHA-256（`5f21f1…`），`--smoke` 仅布局预览 |
| 输入被当 shell 执行 | 仍为数据解析（awk 取值），未知 key 拒绝 |

负例实测（全部 exit≠0）：非法 IPv4、`:81000`、带 scheme/端口 wildcard、URL 带路径/`:443`/userinfo、
非法 namespace、非法 CIDR、错误 provenance、`REPLACE` 占位、无 digest 镜像。正例渲染 6 objects。

## 3. 统筹新探针结果（`r6f-candidate-probes.py --section pack-coder`）

| 用例 | 结果 | 说明 |
| --- | --- | --- |
| `W3-candidate-offline-render` | PASS | exit 0 |
| `W3-Coder-tolerates-runtime-volume-node` | PASS | 记录到 `control-plane:NoSchedule` 容忍 |
| `W3-official-Coder-accepts-wildcard` | PASS | 官方二进制启动 HTTP 监听，无 scheme 错误 |
| `W3-rejects-invalid-IPv4` | PASS | exit 1 |
| `W3-rejects-invalid-Policy-port` | PASS | exit 1 |
| `W1-provided-pack-verifies` | FAIL | W1 运行包校验失败（其范围） |
| `W1-provided-pack-has-all-three-providers` | FAIL | 包内只有 coder/kubernetes 两个 provider，缺 external |
| `W1-W3-runtime-PVC-names-agree` | FAIL | W1 `runtime-pack` vs 约定 `lab-platform-runtime` |

W3 的 5 项全部通过；3 项失败均在 W1 的运行包/命名，已按“提交准确建议、不改他人文件”处理。

## 4. 读取 W2 最终合成清单

用 W2 的 `deploy/candidate-config/validate_candidate.py` 在 candidate profile 下离线渲染（未改其文件），
核对结果与本候选一致：

| 项 | W2 渲染值 | W3 候选 |
| --- | --- | --- |
| Coder service/port | `coder` / `3000` | `coder` / `3000` |
| Coder namespace | `lab-coder-official` | `lab-coder-official` |
| Internal URL | `http://coder.lab-coder-official.svc.cluster.local:3000` | 同 |
| App hostname | `*.apps.coder-candidate.lab.internal`（无 scheme） | 同 |
| Provisioner SA | `coder` | `coder` |
| Policy public/internal | `:8099` / `:8100` | helper 用 internal `:8100` |
| Provisioner token | `secretKeyRef:lab-policy/lab-policy-tokens/provisioner` | `coder-secrets/policy-provisioner-token`（同 namespace 复制） |

**跨 namespace Secret 不能直引**：W2 的 token 在 `lab-policy`，候选在 `lab-coder-official`；
operator 必须把同一值投影到候选 namespace 的 `coder-secrets`，README 已写明。

W2 的 `summary.json` 显示 `deployable=false`，阻塞项为 `images.policy.digest` 与
`images.resources.digest` 缺失——与 W3 的 blocked 清单一致：**6 对象渲染不等于平台就绪**。

## 5. 完整依赖 / blocked 状态

| 依赖 | 提供方 | 当前状态 | 影响 |
| --- | --- | --- | --- |
| 官方 Coder 镜像导入 + digest 复核 | W1 | **blocked**（镜像未导入） | 候选无法启动 |
| 运行包 PV/PVC（含 helper + 3 providers + terraformrc） | W1 | **blocked**（校验失败、缺 external、名称不一致） | Coder 无法执行 terraform/gate |
| 候选 PostgreSQL 持久化 + 恢复核验 | W1 | **blocked** | 无法建库/恢复 |
| Policy 部署（public 8099 / internal 8100 + 分角色 token） | W2 | 渲染可用但 `deployable=false`（镜像 digest 缺失） | runtime/helper 调用失败 |
| Resources 服务 | W1 | blocked（镜像 digest 缺失） | W4 资源页无数据 |
| TLS 证书 + DNS + Caddy 路由 | operator | **未创建** | 外部不可达 |
| 候选 Namespace/PVC 创建 | operator | 未执行 | — |
| 真实终端/IDE/SSH/端口预览 | 现场 | 未执行 | 不能声称连接能力通过 |

## 6. 已执行检查与退出码

```text
sh deploy/coder-candidate/render.sh --inputs inputs.example.env --out /tmp/candidate.yaml   exit 0（6 objects）
check-scheduling.sh（约定 PVC 名）                                                          exit 0
renderer 负例（IPv4/端口/URL/wildcard/namespace/CIDR/provenance/占位）                      全部 exit 1
services/lab-runtime: go vet + go test                                                      ok
services/lab-policy:  go vet + go test                                                      ok
terraform fmt -check / validate / test（5 个 mock plan）                                    通过，5 passed
check-gate.sh                                                                               gate wiring check passed
kubectl kustomize deploy/lab-runtime / deploy/coder-candidate                               16 / 6 objects
```

## 7. 未执行（边界）

集群 apply / server dry-run、镜像导入与 pull 校验、DNS/TLS/Caddy 配置、候选启动与真实 PG 恢复、
终端/Jupyter/VS Code/SSH/端口预览真实验收、真实工作区与账本核对——全部未执行。
`lab-coder-pilot`、`lab-portal`、4190 预览、旧 emptyDir 保持原样。

## 8. 待联合验收与跨 owner 建议

1. **W1**：运行包补 `external` provider、`lab-policy-helper`、可执行位与 `terraformrc` 镜像路径；
   PV claimRef/PVC 名称改为 `lab-platform-runtime`；镜像导入后把真实 manifest digest 写入 provenance。
2. **W2**：把 provisioner token 投影到 `lab-coder-official`（或提供同 namespace Secret 引用），
   并补齐 policy/resources 镜像 digest 使 `deployable=true`。
3. **统筹/operator**：确认 Caddy/443 入口方案（沿用 R6F 的 A/B/C），创建 DNS/TLS/Namespace/PVC，
   再按 `deploy/coder-candidate/README.md` 的顺序执行候选部署与真实验收。
