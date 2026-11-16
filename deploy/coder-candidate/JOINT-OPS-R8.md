# R8 最小真实集群试点：联合执行包（W3，R8F 修订）

状态：**准备稿，未执行**。旧平台（`lab-coder-pilot`、旧门户、遥测、4190）已退役，数据卷与备份保留，
不自动恢复；本轮不复活它们。候选入口仍待 operator 执行。

## 0. 输入与阶段依赖

| 输入 | 提供方 | 取得阶段 | 缺失后果 |
| --- | --- | --- | --- |
| 官方 Coder 镜像 digest + 已导入 | W1 | A 之前 | 候选 Coder 无法启动 |
| 运行包 PVC `lab-coder-official/lab-platform-runtime` | W1 | A 之前 | terraform/gate 不可用 |
| 候选 PG（独立持久、三库/角色） | W1 | A | 无 Coder/Policy 库 |
| IdP 候选（OIDC-only、两位密码支持） | W2 | A | 无登录/无身份 |
| Policy（public 8099 / internal 8100、分角色 token） | W2 | A | 准入/账本不可用 |
| Resources :18710 | W1 | A | 资源页无数据（不阻塞 CPU） |
| 两名测试账号的真实 Coder UUID | W2 | **B** | 不能进入 C |
| 受控模板 UUID/版本 | W2 | **D 之前** | 不能创建真实工作区 |
| TLS 证书 / DNS / Caddy | operator | 最后 | 外部不可达 |

阶段间不跳步：A 不要求 UUID/模板；B 产出 UUID 后才能渲染准入；模板发布要求 Home 与准入已就绪。

## 1. 阶段 A：基础服务（无需身份）

```sh
# 1) 先建 Namespace（Secret 不能 apply 到不存在的 Namespace）
kubectl apply -f target/namespaces.yaml      # lab-candidate-r8 / lab-coder-official /
                                             # lab-policy / lab-idp-candidate / lab-portal-candidate
kubectl get ns lab-candidate-r8 lab-coder-official lab-policy lab-idp-candidate lab-portal-candidate

# 2) 生成 serving TLS 与 Secret（必须早于 Runtime Deployment）
sh deploy/lab-runtime/certs/gen.sh target/certs
sh deploy/lab-runtime/certs/secret.sh target/certs > target/certs/tls-secret.yaml
kubectl apply -f target/certs/tls-secret.yaml

# 3) 渲染阶段 A：真实 W1/W2/W4 输出 + 已核验的私有输入证据
sh deploy/coder-candidate/platform/render-platform.sh --stage A \
  --out target/platform \
  --coder-inputs /secure/candidate.env \
  --tls-dir target/certs \
  --existing-objects /secure/existing-objects.yaml \
  --image-provenance /secure/image-provenance.yaml \
  --runtime-image <registry>/lab-runtime@sha256:<64hex>
# 缺 Namespace/Secret/key/镜像来源/TLS → exit 1，不写 stage-A.yaml

# 4) 应用（operator，待批）：先 Secret 后工作负载
kubectl apply -f target/platform/stage-A.yaml
```

`--existing-objects` 是显式证据清单（kind/namespace/name/reason/source），用于已在现场的
Namespace 或私有 Secret；没有证据的引用一律阻断。`--image-provenance` 为每个镜像提供
`sha256` 与 `source_ref`，64 位字符串本身不算来源证明。TLS Secret 的 CA 与 admission 的
`caBundle` 来自同一次 `--tls-dir`。

## 2. 阶段 B：两名测试身份与 UUID

- 在候选 IdP 建两个合成账号（5 位密码），通过官方 OIDC 登录一次。
- **Coder UUID 与 IdP `sub` 不要求字符串相等**：二者由官方 OIDC 账号关联；Home/Namespace/额度
  **一律以 Coder UUID 为主键**（旧草稿里的“必须等于 IdP sub”是错误要求，已废止）。
- 记录两个 Coder UUID 到本机受控文件；不写入 Git、报告或日志。

## 3. 阶段 C：两阶段准入 + Namespace/零额度/Home

准入渲染**恰好**要求两个不同的规范 UUID v4：

```sh
# Reuse the exact TLS material from stage A: the running Secret and the three
# caBundle entries must come from the same chain. Do not generate a second CA.
sh deploy/lab-runtime/render-pilot.sh --stage admission --tls-dir target/certs \
  --owner-uuid <coder-uuid-1> --owner-uuid <coder-uuid-2> --out target/pilot
sh deploy/lab-runtime/validate-pilot-bundle.sh --bundle target/pilot/pilot-admission.yaml \
  --stage admission --owner-uuid <coder-uuid-1> --owner-uuid <coder-uuid-2>
```

- 0/1/3/重复/非法/全零 UUID 全部拒绝；`Exists`/`NotIn`/空策略/错 owner 的 bundle 被校验拒绝。
- 校验对象就是即将 apply 的 `pilot-admission.yaml`（渲染器写入后自检，失败即删除该文件）。
- 部署次序：先创建 `lab-runtime-webhook-tls` Secret，确认 Runtime Ready，再 apply admission；
  `failurePolicy: Fail` 生效后不再有"先全局后覆盖"的窗口。

随后 Runtime 控制器为这两个 UUID 建立 `coder-u-<uuid>`、**显式 0 额度**、LimitRange、最小
RoleBinding、默认拒绝 NetworkPolicy；W1 的存储任务创建 Home PVC（新目录、硬限额、Retain）。
**初始 0 额度与正式额度的启用次序与 W2 一致**：Home Ready 且准入生效后，才按批准额度更新投影。

## 4. 阶段 D：可信模板与 CPU 工作区

1. W2 发布受控模板（helper 绝对路径、gate 变量、build/reservation/revision 标签）。
2. 用官方 Coder UI/CLI 以测试账号创建 CPU 工作区。
3. 三方证据：Pod Running（`lab-t4-0x`）＋ Namespace Quota 用量变化 ＋ Policy 账本 COMMITTED。

拒绝用例：第二个 workspace 合计超额、直接 `kubectl` 造 Pod（无 binding）、改 nodeSelector/规格、
无 Home（`HOME_NOT_READY`）、Policy 断连（fail closed）。

## 5. 阶段 E：单卡 GPU

Basic 未获批 → 拒绝；管理员批准 1 张 T4（绑定用户/池/规格/期限）→ 仅 1 卡整卡占用；
重复申请或第二卡 → 超额拒绝；停止 → **只有 Pod 消失且 W2 确认 `released=true`** 才恢复额度，
Pending/Terminating 与未知状态保持占用。

## 6. 联合验收表

| # | 场景 | 证据 | 失败即停 |
| --- | --- | --- | --- |
| 1 | CPU Running | Pod/NS Quota/账本三方一致 | Pending 超时 |
| 2 | 跨节点候选调度 | 落在任一 T4 | 落控制节点 |
| 3 | 第二 workspace 超额 | 拒绝且账本不变 | 放行 |
| 4 | Basic 未授权 GPU | 拒绝 code 明确 | 放行 |
| 5 | 批准后 1 卡 | 1 张 T4，COMMITTED | 多卡/换池 |
| 6 | 重复/第二卡 | 拒绝 | 放行 |
| 7 | 无 Home | `HOME_NOT_READY` | 创建成功 |
| 8 | 跨 owner/错 build | 404/拒绝 | 放行 |
| 9 | Policy 不可用 | fail closed | 放行 |
| 10 | Pending/Terminating 停止 | 保持占用 | 提前退账 |
| 11 | 确认释放 | `released=true` 后恢复 | false 仍释放 |
| 12 | Home 重建 | 文件摘要一致 | 数据丢失 |
| 13 | 真实终端 | 输入/缩放/重连 | 仅模拟 |

## 7. 回滚（保留准入保护与真实观察）

Runtime 以 `--mode=all` 同时承担 webhook 后端与释放观察，**不能在处理后负载之前把它停掉**，
否则既失去准入保护，也失去真实 `released` 证据。默认回滚保持 Runtime/Policy 在线。

```sh
# 1) 记录账本与受管负载快照（只读），确认当前占用
kubectl get resourcequota -A | grep "lab-runtime-budget" || true
kubectl get pods -A | grep "coder-u-" || true
#    同时用 W2 的只读命令读取账本/占用并保存

# 2) 冻结创建者：Coder 服务（内置 provisioner 随之停止）与实际外部 provisioner
kubectl -n lab-coder-official scale deployment/coder --replicas=0
kubectl -n lab-coder-official get deploy -l app.kubernetes.io/name=coder
#    外部 provisioner 若存在，用其精确名称单独 scale 0

# 3) 等待创建者 Pod 真正退出（不是看 scale 返回值）
kubectl -n lab-coder-official wait --for=delete pod -l app.kubernetes.io/name=coder --timeout=180s

# 4) 检查受管命名空间里是否还有可再创建 Pod 的控制器
kubectl get rs,sts,ds,job -A | grep "coder-u-" || true

# 5) 停计算：按可信 owner 白名单逐个处理，保留 Runtime/Policy 观察
#    kubectl -n coder-u-<uuid> delete pod <pod> --wait=true

# 6) 等待 W2 的释放证据（released=true）后再确认退账；不要因删除请求提前释放
#    （只读查询命令由 W2 提供）

# 7) 确认无受管负载与在途释放后，才停观察者/相关服务
kubectl get pods -A | grep "coder-u-" || true
kubectl -n lab-runtime-system scale deployment/lab-runtime --replicas=0
kubectl -n lab-coder-official delete service/coder
kubectl -n lab-coder-official delete networkpolicy/coder
kubectl -n lab-coder-official delete configmap/coder-env
kubectl -n lab-coder-official delete serviceaccount/coder
```

保留：全部 Namespace、PVC/PV、Home、PostgreSQL、Policy 账本/Grant、模板、恢复材料。
不删除数据卷或目录；不关闭 gate；不放宽 webhook；不重启已退役旧平台。

### 7.1 仅当需要“完全拆准入”时的额外前置证明

以下条件全部满足才可删除 webhook/VAP，并逐项记录证据：

1. 所有创建者（Coder、外部 provisioner）已无运行中 Pod，且无 ReplicaSet/StatefulSet/DaemonSet/Job
   能在受管命名空间再建 Pod；
2. 受管命名空间内无运行中/待调度工作负载，账本已全部释放并保存快照；
3. 没有在途 admission 请求：用 webhook 的请求计数与 API Server 审计/指标证明，
   **不能只用“Events 无重试”**；
4. 明确此后谁还能创建 Pod，且其不经过受管命名空间；
5. 删除后立即复核 `kubectl get pods -A | grep coder-u-` 为空，并保留删除前快照。

任一条不满足就保持准入在线；这不是默认回滚快捷键。

## 8. 真实入口与路由（单一 origin + NodePort）

唯一公开 origin 为 `https://coder-candidate.lab.internal`：

| 路径 | 上游 | NodePort |
| --- | --- | --- |
| `/lab/`、`/lab/signed-out` | Portal | 30081 |
| 精确前缀 `/api/v2/lab/platform` | Policy public | 30082 |
| 其余官方路径（含 `/@owner/ws.terminal`） | Coder | 30080 |
| `*.apps.coder-candidate.lab.internal` | Coder（保留 WebSocket/Cookie） | 30080 |
| IdP `https://idp-candidate.lab.internal` | Keycloak | 30083 |

实际文件：`deploy/coder-candidate/network/caddy-routes.caddyfile`（含同源分流与 IdP 路径白名单：
仅候选 realm 的 discovery、`protocol/*`、`login-actions/*`、`/resources/*`；`/admin` 与其它 realm 403）。
`network/nodeport-coder.yaml` 是 Coder 的 NodePort 覆盖；Policy 的 Service/NetworkPolicy 由 W2 合入
`network/policy-public-nodeport.patch.yaml` 提案。

实际 Service：`coder-public:30080`、`lab-portal-candidate-public:30081`、`lab-policy-public:30082`（W2）、
`keycloak-public:30083`（仅 8080；管理端口 9000 不发布），对应的 host 源 NetworkPolicy 在
`deploy/coder-candidate/network/pilot-network.yaml`，已作为阶段 A 的 `network` 组件合入最终对象。

网关到 Policy 8099 的显式规则在 `pilot-network.yaml`（`lab-policy-public-ingress`，仅
`10.0.0.179/32` 到 8099，8100 未放开）。联合窗口必须核对跨节点 NodePort 的 NAT 后源地址
（Calico 可能改写为节点地址），再决定是否需要调整为节点 CIDR；静态规则存在不等于抓包证明连通。

**防 NodePort 直连绕过**：Caddy 的路径白名单只保护经网关的流量，直连 30083 仍可访问 Keycloak。
因此联合窗口必须同时确认：Keycloak 管理端口（9000/管理路径）不发布、节点防火墙只允许
host 网关访问 30083，且 `/admin` 在 Keycloak 层同样不可匿名访问。验证步骤（NodePort 是 HTTP，不能用 `curl -k https` 把协议错误当成“已封禁”）：
`curl -sS -o /dev/null -w "%{http_code}" http://<node>:30083/admin/master/console` 应为 4xx/404；
`http://<node>:30083/realms/lab-candidate/protocol/openid-connect/auth` 应为 200；
`http://<node>:30083/realms/master/protocol/openid-connect/auth` 应为 4xx。

内部 Policy `:8100`、IdP 管理面、Coder metrics 一律不发布。DNS/TLS/证书/Caddy 的正式修改
仍为 operator 最后步骤；W3 只交离线路由与验证方法。
