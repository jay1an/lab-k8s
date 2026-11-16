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
# 1) 基础 Runtime（不含任何准入对象）
sh deploy/lab-runtime/render-pilot.sh --stage base --out target/pilot
sh deploy/lab-runtime/validate-pilot-bundle.sh --bundle target/pilot/pilot-base.yaml --stage base
kubectl apply -f target/pilot/pilot-base.yaml        # operator，待批

# 2) W1 PG / W2 Policy / IdP / W1 Resources / 官方 Coder 候选
#    各自清单由 W1/W2 提供，本文件不复制其内容
```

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

## 7. 回滚（先冻结创建者，保数据）

**顺序不能反**：先冻结创建者，避免“删了准入但 Coder 还能创建”的窗口。

```sh
# 1) 冻结所有候选创建者（先停创建，保留现有对象与账本）
kubectl -n lab-coder-official scale deployment/coder --replicas=0
kubectl -n lab-runtime-system scale deployment/lab-runtime --replicas=0

# 2) 核对并记录受管负载/账本/卷（只读）
kubectl get pods -n lab-coder-official -o wide
kubectl get pods -A | grep "coder-u-" || true
kubectl get resourcequota -A | grep "lab-runtime-budget" || true
#    同时在 Lab API 读取账本/占用快照（W2 提供只读命令），写入受控记录

# 3) 确认没有新的受管创建后，才移除准入
kubectl delete validatingwebhookconfiguration lab-runtime-workspace
kubectl delete validatingadmissionpolicybinding lab-runtime-static-pod lab-runtime-static-workload
kubectl delete validatingadmissionpolicy lab-runtime-static-pod lab-runtime-static-workload

# 4) 最后删除 Runtime / Coder 工作负载（按精确名称）
kubectl -n lab-runtime-system delete deployment/lab-runtime
kubectl -n lab-runtime-system delete service/lab-runtime
kubectl -n lab-coder-official delete deployment/coder
kubectl -n lab-coder-official delete service/coder
kubectl -n lab-coder-official delete networkpolicy/coder
kubectl -n lab-coder-official delete configmap/coder-env
kubectl -n lab-coder-official delete serviceaccount/coder
```

保留：全部 Namespace、PVC/PV、Home、PostgreSQL、Policy 账本/Grant、模板、恢复材料。
**不删除**任何数据卷或目录；不关闭 gate；不放宽 webhook；不重启已退役的旧平台。
若必须恢复服务，按相反顺序：先恢复 Runtime 与准入（Ready），再恢复 Coder 创建者。

## 8. 真实入口与路由（无 ingress-nginx）

现场没有 Ingress/IngressClass；host 侧 `lab-portal-gateway.service`（Caddy）配置普通用户不可读，
不能假设它能直接解析 ClusterIP。建议候选发布统一走 **NodePort + host Caddy 反代**：

| 公开名字 | 上游 | 建议 NodePort | 说明 |
| --- | --- | --- | --- |
| `coder-candidate.lab.internal` | `lab-coder-official/coder:3000` | 30080 | 主站；WebSocket 升级、Cookie、官方登录回跳 |
| `*.apps.coder-candidate.lab.internal` | 同上 | 30080 | 应用通配；保留 `Upgrade`/`Host` 头 |
| Portal 公开路径 `/lab/` | `lab-portal-candidate:8080` | 30081 | 仅静态页与同源 `/api/v2/lab/platform` |
| Policy 公共同源 API | `lab-policy-public:8099` | 30082 | 只经 Caddy 暴露，浏览器同源 |
| 退出页/POST logout | Portal `/lab/signed-out` | 30081 | 由 W4 页面与 Caddy 路由承接 |

**不公开**：Policy internal `:8100`、IdP 管理面、Coder 内部 metrics。
NetworkPolicy 放通 host 源（`10.0.0.179/32`）到上表端口；不新增全通配放行。
验证（operator，最终步骤）：`curl -fsS http://10.0.0.179:30080/healthz` 等逐项连通，
再挂 Caddy 路由与证书；Caddy 配置的读取/修改属 operator root 动作，worker 不执行。
