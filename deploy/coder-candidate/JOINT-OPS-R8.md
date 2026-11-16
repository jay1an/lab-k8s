# R8 最小真实集群试点：联合执行包（W3）

状态：**准备稿，未执行**。所有阶段都要求先具备输入，否则入口拒绝渲染/执行。
本文件是 W3 的联合操作包；最终版本必须消费统筹合成的同一 `source_ref` 的 W1/W2 产物。

## 0. 输入与阻塞状态

| 输入 | 提供方 | 本次现场状态 | 阻塞后果 |
| --- | --- | --- | --- |
| 官方 Coder 镜像 digest + 已导入 | W1 | 仅有记录 digest，**镜像未导入** | 候选 Coder 无法启动 |
| 运行包 PVC `lab-coder-official/lab-platform-runtime`（helper/terraform/3 providers/terraformrc/哈希/可执行位） | W1 | 现场无该 PVC | Coder 无法执行 terraform 与 gate |
| 候选 PostgreSQL（独立持久、独立库/角色） | W1 | 未创建 | 无 Coder/Policy 数据库 |
| 测试 IdP realm/client + 两名测试账号（5 位密码） | W2 | R7 为本机候选，**集群身份服务未部署** | 无法取得真实 UUID |
| Policy 部署（public `:8099` / internal `:8100`、分角色 token、镜像 digest） | W2 | 现场无 `lab-policy` | 准入/账本不可用 |
| Resources 服务（`:18710`） | W1 | 现场无 `lab-resources` | 资源页无数据（不影响 CPU 试点） |
| 受控模板发布（模板/版本 UUID、gate 变量、helper 绝对路径） | W2 + 统筹 | 无 | 无法创建真实工作区 |
| TLS 证书 + DNS + Caddy 路由 | operator | 未创建 | 外部不可达 |
| 候选 Namespace/PVC 创建 | operator | 未执行 | 无运行位置 |

**获取顺序**：W1 产物/digest/库 → 部署 PG → W2 IdP + Policy → 两名测试账号 → UUID →
准入两阶段渲染 → Namespace/Home → 模板发布 → CPU → GPU。任一步缺失则停在当前阶段，
不得用占位值进入下一步。

## 1. 现场只读刷新（2026-11-16，W3 复核）

| 项 | 结果 |
| --- | --- |
| 节点 | 3 Ready（v1.36.6，amd64）；`lab-control-01` control-plane，`lab-t4-01/02` worker |
| Taint | 仅 `lab-control-01: node-role.kubernetes.io/control-plane:NoSchedule`；两台 T4 无 taint |
| GPU | `lab-t4-01/02` 各 `nvidia.com/gpu=2`（可分配，非保证空闲） |
| 命名空间 | 无 `lab-coder-official`、`lab-policy`、`lab-runtime-system`、`lab-resources` |
| 既有平台 | `lab-coder-pilot`、`lab-coder-pilot-ws`、`lab-portal`、`lab-ssh`、`lab-storage-system` 保持不动 |
| 准入 | `ValidatingWebhookConfiguration` 为空 |
| 存储 | 无 StorageClass；候选 Home 必须用 W1 的静态 PV/PVC 或已核验临时 NFS |
| 入口 | 无 Ingress/IngressClass；host 侧 `lab-portal-gateway.service`（Caddy）配置不可读 |

## 2. 阶段化执行

### 阶段 A：基础服务（operator，全部待批）

1. 创建 Namespace：`lab-coder-official`、`lab-policy`、`lab-runtime-system`、`lab-resources`。
2. 部署 PostgreSQL（W1 清单，独立持久卷）+ 建库/角色；**不恢复旧库、不迁移旧账号**。
3. 部署 Policy（W2 渲染产物；public 8099 / internal 8100），Secret 用原生 `secretKeyRef`。
4. 部署 Resources（W1）。
5. 部署 IdP（W2 集群配置）与官方 Coder 候选（`deploy/coder-candidate`）。
6. 最后配置 DNS/TLS/Caddy（见 §6），先内网直连验证，再挂入口。

证据：各 Deployment Ready；`kubectl -n lab-policy get svc` 有 public/internal 两个 Service；
Coder `/healthz` 200；Policy `/meta` 返回 v1.1。

### 阶段 B：两名测试身份 → 真实 UUID

操作：在候选 IdP/Coder 中创建两个合成账号（5 位密码，非现网账号），登录一次并记录
**真实 Coder UUID**（`coder users list` 或 API）。

证据：两个 UUID 形如 `8-4-4-4-12`，与 IdP subject 一致；不写入 Git/报告。

### 阶段 C：限定范围的准入与用户 Namespace（**两阶段渲染**）

UUID 未取得前**拒绝**渲染（脚本无「全群匹配」回退）：

```sh
sh deploy/lab-runtime/render-pilot.sh --owner-uuid <uuid1> --owner-uuid <uuid2> --out target/pilot-scope
```

产物 `webhook.yaml` / `static-rules.yaml` 的 `namespaceSelector` 同时含：

```
matchLabels:      lab.example/managed-by: lab-runtime
matchExpressions: lab.example/owner-id In [<uuid1>, <uuid2>]
```

离线证据（已执行）：

| Namespace 标签 | 期望 | 实测 |
| --- | --- | --- |
| managed-by + uuid1 | 匹配 | MATCH |
| managed-by + uuid2 | 匹配 | MATCH |
| managed-by + 其它 UUID | 不匹配 | no-match |
| managed-by 但无 owner | 不匹配 | no-match |
| kube-system | 不匹配 | no-match |
| lab-coder-pilot | 不匹配 | no-match |
| lab-portal | 不匹配 | no-match |

同时 `check-pilot-invariants.sh` 验证：3 个 webhook 均 `failurePolicy: Fail` 且带 owner 作用域、
2 个 VAP 同样受限、runtime ClusterRole 无通配 verbs、provisioner 角色不能改 Namespace/Quota、
runtime Pod 非 root/只读根/无 hostPath、存在 NetworkPolicy 与 PDB。

随后：部署 Runtime（controller + admission）→ 由 controller 为这两个 UUID 创建
`coder-u-<uuid>`、显式 0 额度、LimitRange、最小 RoleBinding、默认拒绝 NetworkPolicy；
W1 的存储任务创建 Home PVC（新测试目录、硬限额、Retain）。准入在此之后才挂上。

TLS 次序：先创建 webhook 的 `lab-runtime-webhook-tls` Secret，再 apply webhook 配置；
`failurePolicy: Fail` 生效前必须确认 Runtime 两副本 Ready。

### 阶段 D：CPU 模板与真实创建

1. W2 发布受控模板（helper 绝对路径 `/opt/lab/runtime/bin/lab-policy-helper`，gate 变量齐全）。
2. 用官方 Coder UI/CLI 以测试账号创建 CPU 工作区（不做门户创建接口）。
3. 证据三件：Pod Running 且落在 `lab-t4-0x`；Namespace 的 ResourceQuota 用量变化；
   Policy 账本 COMMITTED/占用增加。

拒绝用例（同一阶段）：第二个 workspace 合计超额 → 拒绝；直接 `kubectl` 造 Pod（无 binding）
→ 拒绝；改 nodeSelector/规格 → 拒绝；无 Home → `HOME_NOT_READY`。

### 阶段 E：单卡 GPU

1. Basic 账号未获批 → 创建 1 卡 GPU 被拒（`APPROVAL_REQUIRED`/`ACCESS_DENIED`）。
2. 管理员批准 1 张 T4（Grant 绑定用户+池+规格+期限）。
3. 创建后仅 1 卡整卡占用；重复申请/第二个 GPU 工作区 → 超额拒绝。
4. 停止 → Pod 消失且 W2 确认 `released` → 额度恢复；Pending/Terminating 期间保持占用。

## 3. 联合验收表（成功与拒绝）

| # | 场景 | 期望证据 | 失败即停 |
| --- | --- | --- | --- |
| 1 | CPU 工作区 Running | Pod/NS/Quota/账本三方一致 | Pending 超时 |
| 2 | 跨节点候选调度 | Pod 落在任一 T4 节点 | 落控制节点 |
| 3 | 第二 workspace 超额 | 拒绝 + 账本不变 | 放行 |
| 4 | Basic 未授权 GPU | 拒绝 code 明确 | 放行 |
| 5 | 批准后 1 卡 | 1 张 T4，账本 COMMITTED | 多卡/换池 |
| 6 | 重复/第二个 GPU 超额 | 拒绝 | 放行 |
| 7 | 无 Home | `HOME_NOT_READY` | 启动成功 |
| 8 | 跨 owner / 错 build | 404/拒绝 | 放行 |
| 9 | Policy 不可用 | 受管创建 fail closed | 放行 |
| 10 | Pending/Terminating 停止 | 保持占用，不提前退账 | 提前释放 |
| 11 | 确认释放 | `released=true` 后额度恢复 | false 仍释放 |
| 12 | Home 重建保留 | 文件摘要一致 | 数据丢失 |
| 13 | 真实终端 | 输入/缩放/断线重连 | 仅模拟 |

## 4. 回滚（保数据）

只删候选自身对象，按白名单：

```sh
kubectl -n lab-runtime-system delete deployment/lab-runtime
kubectl -n lab-runtime-system delete service/lab-runtime
kubectl delete validatingwebhookconfiguration lab-runtime-workspace
kubectl delete validatingadmissionpolicybinding lab-runtime-static-pod lab-runtime-static-workload
kubectl delete validatingadmissionpolicy lab-runtime-static-pod lab-runtime-static-workload
kubectl -n lab-coder-official delete deployment/coder
kubectl -n lab-coder-official delete service/coder
kubectl -n lab-coder-official delete networkpolicy/coder
kubectl -n lab-coder-official delete configmap/coder-env
kubectl -n lab-coder-official delete serviceaccount/coder
```

保留：全部 Namespace、PVC/PV、Home、PostgreSQL、Policy 账本/Grant、模板、旧 emptyDir、
`lab-portal`/`lab-ssh`/`lab-storage-system`。**不关闭 gate、不放宽 webhook、不删除数据卷**。

## 5. 最后的管理员步骤（单列，不在此执行）

- 镜像：在节点上按 digest 导入官方 Coder 镜像（`ctr images import`）并核对 digest。
- 证书：由现场 CA 为 `coder-candidate.lab.internal` 与 `*.apps.coder-candidate.lab.internal` 签发。
- DNS：两个名字指向候选入口。
- Caddy：在 `lab-portal-gateway` 中新增 host 路由到 `coder.lab-coder-official.svc:3000`，
  保留 WebSocket/Cookie/回跳；内部 8100 不进外部路由。
- NFS：为测试 Home 建新导出目录并设置硬限额（W1 执行器）。

## 6. 与 W1/W2 的接口确认点

- 运行包：PVC 名称 `lab-platform-runtime`、namespace `lab-coder-official`、挂载
  `/opt/lab/runtime`、`bin/{terraform,lab-policy-helper}`、`providers/{coder,kubernetes,external}`、
  `terraformrc` 指向 `/opt/lab/runtime/providers`、可执行位与 `SHA256SUMS`。
- Policy：`LAB_POLICY_CODER_PORT=3000`、`LAB_POLICY_CODER_NAMESPACE=lab-coder-official`、
  `LAB_POLICY_CODER_SERVICE=coder`、app hostname 无 scheme、provisioner SA `coder`；
  provisioner token 需投影到 `lab-coder-official`（不能跨 namespace 直引）。
- 模板：helper 绝对路径、gate 变量、build/reservation/revision 标签与 UID/GID 来自 gate。
