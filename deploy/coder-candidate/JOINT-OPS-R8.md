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
# 0) 先在本地生成 webhook TLS 证书与 Secret；Deployment 会挂载它，
#    缺 Secret 时 Pod 无法启动，fail-closed webhook 也就没有后端。
sh deploy/lab-runtime/certs/gen.sh target/certs
sh deploy/lab-runtime/certs/secret.sh target/certs > target/certs/tls-secret.yaml

# 1) 生成阶段 A 平台清单（W1 PG/卷、W2 Policy/IdP、W4 Portal、W3 Runtime/Coder）
sh deploy/coder-candidate/platform/render-platform.sh --stage A \
  --out target/platform \
  --coder-inputs /secure/candidate.env \
  --tls-dir target/certs
#    输出 target/platform/stage-A.yaml 与 PLAN.json；缺任一来源即 exit 1、
#    不写 apply 文件（PLAN.json 列出缺失对象/私有输入）

# 2) 应用顺序（operator，待批）：先 Secret，再基础对象，最后 Coder
kubectl apply -f target/certs/tls-secret.yaml
kubectl apply -f target/platform/stage-A.yaml
```

W2 的 `lab-runtime-policy-token` Secret 必须在 Runtime Deployment 之前存在（同一阶段），
不属于 C 阶段。身份未知不影响本阶段。

`--stage base` 的 bundle **不含**任何 ValidatingWebhookConfiguration/VAP，避免先后应用两套互相覆盖的准入。
验证：Runtime 两副本 Ready（`/readyz` 200）；Policy `/meta` 1.1；Coder `/healthz` 200；PG 可连。

## 2. 阶段 B：两名测试身份与 UUID

- 在候选 IdP 建两个合成账号（5 位密码），通过官方 OIDC 登录一次。
- **Coder UUID 与 IdP `sub` 不要求字符串相等**：二者由官方 OIDC 账号关联；Home/Namespace/额度
  **一律以 Coder UUID 为主键**（旧草稿里的“必须等于 IdP sub”是错误要求，已废止）。
- 记录两个 Coder UUID 到本机受控文件；不写入 Git、报告或日志。

## 3. 阶段 C：两阶段准入 + Namespace/零额度/Home

准入渲染**恰好**要求两个不同的规范 UUID v4：

```sh
sh deploy/lab-runtime/render-pilot.sh --stage admission \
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

## 7. 回滚（默认保留准入与数据）

默认回滚**不移除 webhook/VAP**。只有“完全拆准入”这种独立操作才走 §7.1 的严格前置证明。

```sh
# 1) 冻结候选创建者：Coder 与外部 provisioner
kubectl -n lab-coder-official scale deployment/coder --replicas=0
kubectl -n lab-runtime-system scale deployment/lab-runtime --replicas=0

# 2) 等待它们真正退出，而不是只看 scale 返回
kubectl -n lab-coder-official wait --for=delete pod -l app=coder --timeout=180s
kubectl -n lab-runtime-system wait --for=delete pod -l app.kubernetes.io/name=lab-runtime --timeout=180s

# 3) 检查是否还有受管工作负载控制器（ReplicaSet/StatefulSet/DaemonSet/Job 都是创建者）
kubectl get rs,sts,ds,job -A | grep "coder-u-" || true
kubectl get pods -A | grep "coder-u-" || true

# 4) 记录受管负载与账本快照（只读），确认没有新创建
kubectl get resourcequota -A | grep "lab-runtime-budget" || true
#    同时用 W2 的只读命令读取账本/占用，写入受控记录

# 5) 需要停计算时，只按可信 owner 白名单逐个处理，并观察 W2 的 released 证据
#    kubectl -n coder-u-<uuid> delete pod <pod>   # 仅在该 owner 的受管命名空间
#    等待 Policy 账本出现 released=true 后再确认释放；不因删除请求提前退账

# 6) 最后才停相关服务（准入仍保持 Fail，保护不撤）
kubectl -n lab-coder-official delete service/coder
kubectl -n lab-coder-official delete networkpolicy/coder
kubectl -n lab-coder-official delete configmap/coder-env
kubectl -n lab-coder-official delete serviceaccount/coder
```

保留：全部 Namespace、PVC/PV、Home、PostgreSQL、Policy 账本/Grant、模板、恢复材料。
不删除数据卷或目录；不关闭 gate；不放宽 webhook；不重启已退役旧平台。

### 7.1 仅当需要“完全拆准入”时的额外前置证明

以下条件**全部满足**才可删除 webhook/VAP，且必须单独记录证据：

1. Coder 与外部 provisioner 已无运行中副本（不只是 scale=0，Pod 已删除）；
2. 所有受管命名空间内没有 ReplicaSet/StatefulSet/DaemonSet/Job 等可再创建 Pod 的控制器；
3. 没有待创建的 admission 请求（`kubectl get events` 无持续重试），且账本快照已保存；
4. 已经明确“谁在此后仍可创建 Pod”，并确认其不经过受管命名空间；
5. 删除后立即复核 `kubectl get pods -A | grep coder-u-` 为空。

任一条不满足就保持准入在线；这不是默认回滚快捷键。

## 8. 真实入口与路由（NodePort + host Caddy）

现场无 Ingress/IngressClass。host 侧 Caddy 是 host 进程，不能假定能解析 ClusterIP；
候选统一走 **NodePort**，由 Caddy 反代。实际文件见 `deploy/coder-candidate/network/`：

| 公开名字 | NodePort | 上游 | 文件 |
| --- | --- | --- | --- |
| `coder-candidate.lab.internal` | 30080 | `lab-coder-official/coder:3000` | `network/nodeport-coder.yaml` |
| `*.apps.coder-candidate.lab.internal` | 30080 | 同上（WebSocket/Cookie 保留） | 同上 |
| Portal `/lab/`、退出页 | 30081 | `lab-portal-candidate:8080` | Caddy 片段 |
| Lab 公开 API `/api/v2/lab/platform/` | 30082 | `lab-policy-public:8099` | `network/policy-public-nodeport.patch.yaml`（交 W2） |
| IdP issuer `/realms/*/protocol/openid-connect/*` 等 | 30083 | `lab-idp-candidate/keycloak:8080` | Caddy 片段 |
| 官方 logout 回跳 | 30080 | Coder 官方 logout | Caddy 片段 |

- `deploy/coder-candidate/network/caddy-routes.caddyfile` 给出可直接并入 Caddy 的路由与
  **IdP 路径白名单**（仅 OIDC/登录动作/resources），`/admin/*` 等管理面统一 403；
- 直连 NodePort 仍可能绕过 Caddy，因此 IdP 管理路径的封禁必须同时由
  IdP 自身（admin 端口不发布）与节点防火墙约束保证，不能只靠 Caddy；
- 内部 Policy `:8100`、IdP 管理面、Coder metrics 不发布；
- Policy 的 Service/NetworkPolicy 改动属 W2，W3 只交 `policy-public-nodeport.patch.yaml` 提案；
- DNS/TLS/证书与 Caddy 配置的正式修改仍为 operator 最后步骤，worker 未执行。
