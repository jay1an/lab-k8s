# Lab AI Infrastructure Platform：总体架构与实施路线

> **版本**：v1.0 ｜ **日期**：2026-11-13  
> **状态**：架构决策与开发实施基线（不是可直接无审核运行的安装脚本）  
> **技术路线**：Coder Community + Kubernetes + 独立 Lab API / Policy + NAS / Local SSD  
> **文档正文**：中文；**平台 UI、角色、资源池、API 和配置标识**：英文。

## 0. 执行摘要

实验室需要把多台 CPU/GPU 服务器组织为共享计算资源池，给成员提供类似云开发环境的体验，并保留系统研究时临时独占物理机的自由度。

**最终选型**：

1. **保留原版 Coder Community**：登录、Workspace 创建与生命周期、Web Terminal、`coder ssh`、VS Code Remote SSH、Web IDE/JupyterLab、端口转发。不重写其连接协议、`coder_agent` 或基本 Workspace 管理功能。
2. **Kubernetes 是资源控制底座**：整卡 GPU 分配、CPU/RAM 调度、Pod 创建与故障恢复、用户隔离、多节点网络。初期**不引入 HAMi、MIG 或 GPU time-slicing**。
3. **自研 Lab API / Policy Controller**：用户等级、资源池等级、配额、审批与临时授权、审计；在受信任的后端和 K8s 准入层执行，不以网页按钮隐藏作为安全控制。
4. **存储三层**：NAS Persistent Home（用户数据权威副本）+ Node Shared Cache（跨 Pod 保留、可淘汰的 SSD 公共缓存）+ Ephemeral Scratch（Pod 临时高速写入）。
5. **先运行 Coder 官方 Helm 版本**，定制 Terraform 模板与独立服务；只有明确遇到公开 API / 模板无法覆盖的需求，再考虑 Fork Coder 前端或后端。
6. **控制节点上的编程 Agent 负责协助实施，不是常驻集群超级管理员**。所有变更应版本化、可审核、可回滚。

> **非目标（v1）**：GPU 显存切片、自动计费、跨节点无中断容器迁移、复杂分布式训练队列、完整私有云门户、Coder 多副本 HA、自建 Ceph、在所有节点上运行 privileged 容器。

---

## 1. 已知条件与待确认项目

### 1.1 已明确的需求

| 项目 | 已确定的方向 |
|---|---|
| Kubernetes Control Plane | 3 台纯 CPU 节点，计划 stacked etcd + API 高可用入口 |
| Compute Workers | 多台 GPU/CPU 计算节点；GPU 型号异构 |
| GPU 分配 | 第一阶段整卡独占，已分配 GPU 不再分配给其他 Pod |
| 用户终端 | 浏览器、Mac/Windows/Linux 上的 VS Code、SSH、JupyterLab、AI CLI |
| Coder | Community 免费版，优先不改源码 |
| 网络 | NAS → 交换机 25GbE；计算节点 → 交换机 10GbE |
| 节点磁盘 | 每台计算节点约 512 GB 系统 SSD，另外若干 TB 数据 SSD |
| NAS | 用户 Home、公共模型与数据集、重要训练产物 |
| 权限 | Basic / GPU / All-Pool Member；CPU / Standard GPU / Premium GPU Pool |
| 特殊研究 | Worker 经管理员排空、隔离后可以临时脱离集群，整机独占 |

### 1.2 开始部署前必须调查

- 三台控制节点 CPU/内存、磁盘类型、网络拓扑、UPS；确认 etcd 所在磁盘的稳定性。
- GPU 节点的型号、GPU 数量、NVIDIA Driver、系统版本、数据 SSD 挂载点，是否有独立 CPU Worker。
- NAS 支持哪些协议（优先验证 NFSv4）、服务器端 ACL/配额/快照、NAS 管理员权限；确认有效读写吞吐，而不仅是 25GbE 网口。
- 实验室 DNS、可用 HTTPS 域名、校园网远程访问方式（VPN 或经批准的公网网关）。
- 网络 CNI 选型、集群 Pod/Service CIDR 与实验室 LAN 是否冲突；跨节点流量是否走 10GbE。
- 用户总人数、同时在线工作空间数量、存储使用规模与峰值训练作业数。

**关键前提**：Kubernetes 三控制平面高可用需要独立、可用的 API VIP/负载均衡入口；仅有三个 `kube-apiserver` 不等于可用的 HA。不要把用于普通计算的 CPU Pool 建在控制节点上。

---

## 2. 总体架构

```text
                    Lab Members (Web / VS Code / SSH)
                                   |
                         VPN or HTTPS Gateway
                                   |
                  +----------------+----------------+
                  |                                 |
             Lab Portal                         Coder Web/API
       (custom, later phase)             (Coder Community, 1 replica)
                  |                                 |
               Lab API  <---- Coder REST API ------+
       (role / quota / approvals)                   |
                  |                         Terraform Provisioner
                  |                                 |
          Trusted Grant / Admission <---------- Kubernetes API
                  |                                 |
                  +-----------------+---------------+
                                    |
                         K8s HA Control Plane
                  (3 CPU nodes, stacked etcd, API VIP)
                                    |
                      Scheduler + CNI + CSI + GPU Plugin
                                    |
          +-------------------------+--------------------------+
          |                         |                          |
       CPU Worker             Standard GPU Worker         Premium GPU Worker
       Workspace                Workspace                    Workspace
       coder_agent              coder_agent                  coder_agent
       code-server              JupyterLab                   PyTorch/vLLM
          |                         |                          |
          +-------------------------+--------------------------+
                                    |
                NAS: User Home / Models / Datasets / Results
                      (canonical data, NFS CSI / ACL)

           Each Worker data SSD:
              /cache  -> shared immutable cache, survives Pod restart
              /scratch -> per-Pod temporary work, reclaimed after use
```

### 2.1 组件职责：谁管什么

| 组件 | 做什么 | 不负责什么 |
|---|---|---|
| Coder Server (`coderd`) | Coder 用户、模板、Workspace 元数据、连接入口、Web | 全局 GPU 调度、NAS 备份、审批授权强制执行 |
| Coder Provisioner + Terraform | 把模板参数转成 Kubernetes 资源创建/更新操作 | 决定业务上谁有资格使用 Premium GPU |
| Coder Workspace Agent | 工作空间 SSH、终端、应用连接、启动脚本及状态上报 | 大模型推理；**不是 GPU 上的 AI Agent** |
| Kubernetes | CPU/RAM/GPU 调度、对象控制、资源配额、网络与存储挂载 | 对 Coder 用户等级自动作出业务审批 |
| Lab API | 用户角色、资源申请、审批、租期、审计、对外 API | 直接替代 Coder SSH 连接机制 |
| Policy / Admission | 在资源创建时执行不可绕过的安全规则 | 仅信任 Pod 自填的 `approved=true` 标签 |
| NAS | 用户长期文件、共享权威数据 | 高速 Scratch、所有临时缓存 |
| Node Cache Manager | 共享模型/数据缓存、校验、淘汰 | 持有用户长期数据的唯一副本 |

### 2.2 部署在哪里

- **Control Plane 3 节点**：`kube-apiserver`、etcd、Scheduler、Controller Manager。默认保留 `NoSchedule` 污点。
- **Platform Services**：Coder、Lab API、Ingress、监控、PostgreSQL。初期可受控地调度在 CPU 控制节点，但必须给 Pod 设置资源 requests/limits、专用节点亲和性和必要的 tolerations。若控制节点资源有限，应增设稳定的 **CPU platform worker** 承载平台服务。
- **Compute Workers**：用户 Workspace Pod / 后续 Training Job Pod；GPU Worker 使用 NVIDIA Container Toolkit 和 NVIDIA Device Plugin。
- **数据库**：Coder PostgreSQL 独立持久化、定期备份；Lab API 可使用自己的数据库或同一 PostgreSQL 实例中的**独立 database 与权限账户**，不直接改写 Coder 内部数据库表。

> Coder Community 单副本可以依靠 K8s 重启/重建，但**不能把它等同于 Coder 多副本 HA**。三 Master 的提升在于即使一台 Control Plane 故障，K8s API/调度/控制通常仍能继续；当唯一 `coderd` 发生故障时，Coder Web 和部分连接仍可能短暂中断。

---

## 3. 保留和增强的用户体验

### 3.1 必须原样保留

1. **Coder Web**：用户登录、Workspace 列表、Start/Stop/Delete、模板选择、连接按钮。
2. **Workspace 生命周期**：每人可以拥有多个 Workspace；启动时分配容器资源，停止时释放 GPU；重要数据不因 Pod 删除而消失。
3. **SSH**：通过 `coder ssh` / `coder config-ssh`；普通同学不需要物理 GPU Worker 的 SSH 账户。
4. **VS Code Desktop**：使用 Coder 官方连接方式或 Remote SSH。
5. **Web Terminal**：浏览器使用 Shell。
6. **JupyterLab**：在 Workspace 镜像中预装，由启动脚本运行，通过 `coder_app` 在 Workspace 详情页添加按钮。
7. **可选**：`code-server` 浏览器 VS Code、端口转发、File Browser、Claude Code/Codex CLI（使用其各自账户或 API 服务）。

### 3.2 JupyterLab 的正确集成方式

- 不必重新开发 Notebook Web UI。模板内使用 `coder_app` 把 JupyterLab 注册为工作空间应用。
- JupyterLab 运行在**用户 Workspace Pod 内**，并不是每个用户共用 Control Plane 的一个 Jupyter 服务。
- 在受信任的 Coder 应用代理保护下配置访问，并限制应用共享权限（例如 `owner`）；不得把关闭 Jupyter Token 的示例照搬成公开监听的无认证公网服务。
- 可以在镜像中预装 Python、JupyterLab、PyTorch，而不是每次 Pod 启动都 `pip install`。
- 分别维护 CPU、GPU 两类基础镜像；用户可安装个人 Python 包，但可重建的包缓存转到本地 SSD。

### 3.3 建议的 Workspace 模板

| 模板名 | 典型功能 | 资源 |
|---|---|---|
| `lab-cpu-dev` | Python/Go、JupyterLab、VS Code、SSH | CPU Pool |
| `lab-gpu-dev` | CUDA/PyTorch、JupyterLab、VS Code、SSH | Standard GPU Pool |
| `lab-premium-gpu` | 高性能 GPU 计算、模型训练与推理 | Premium GPU Pool，仅授权用户 |

所有模板尽可能复用同一套可信的 Terraform 模块和 Docker 镜像构建流水线。**模板下拉选项用于改善体验，不是安全边界。**

---

## 4. 英文角色、资源池与审批体系

### 4.1 标识规范

| 类别 | English UI Name | ID |
|---|---|---|
| Member role | Basic Member | `basic` |
| Member role | GPU Member | `gpu` |
| Member role | All-Pool Member | `advanced` |
| Platform role | Platform Admin | `admin` |
| Resource pool | CPU Pool | `cpu` |
| Resource pool | Standard GPU Pool | `gpu-standard` |
| Resource pool | Premium GPU Pool | `gpu-premium` |
| Reserved | System Pool | `system` |

用户业务等级与 Kubernetes 管理员权限**完全独立**。All-Pool Member 不是集群管理员，也不能不受配额限制地占有 GPU。

### 4.2 权限矩阵

| Role \ Pool | CPU Pool | Standard GPU Pool | Premium GPU Pool |
|---|---|---|---|
| Basic Member | Direct | Approval | Approval |
| GPU Member | Direct | Direct | Approval |
| All-Pool Member | Direct | Direct | Direct |

即使为 `Direct`，仍需满足用户并发数量、CPU/RAM/GPU 额度、空闲资源和最长使用时间。审批产生**有范围、数量、失效时间**的临时 Grant，不改变基础用户等级。建议管理员可审批，但不把管理员权限赋予高等级研究成员。

### 4.3 K8s 强制执行（不可只靠 Coder 页面）

推荐：

- Node Label：`lab.io/pool=cpu|gpu-standard|gpu-premium`；仅由集群管理员更改。
- Premium GPU 节点采用 `NoSchedule` Taint，模板必须在获授权时附带对应容忍；**Toleration 并非授权凭证**。
- 每用户 Namespace / ResourceQuota / LimitRange；限制 CPU、内存、Pod 数及 `requests.nvidia.com/gpu`（实际还须按集群所用资源键及准入方式验证）。
- 用 Admission Webhook / Policy Controller 对节点池、GPU 规格、PVC 引用和资源 Grant 执行强制校验；拒绝无效或过期授权。
- 不允许普通成员管理 Terraform 模板、修改 Node Label、创建 privileged Pod、挂载宿主机任意 `hostPath`、读取其他用户 Secret。
- Kubernetes `ServiceAccount` 可能只看到 **Coder Provisioner** 作为 Pod 创建者，而不是实际同学：不能相信请求内可伪造的 `owner_id`、`approved` 或普通标签。必须有服务端可验证的工作空间/用户/规格/授权绑定，并保护重放与并发申请。

**MVP 安全退路**：在可信身份绑定和 Admission 强制校验完成前，不开放可由普通用户自助创建的 Premium GPU 模板；高性能节点由管理员人工审批并以受控方式分配。不要用“前端按钮隐藏”替代后端防护。

### 4.4 资源申请状态机

```text
Submitted -> Validating ----> Rejected
                  |
                  +---- allowed by default ----> Approved
                  |
                  +---- needs approval --------> PendingApproval
                                                     |
                                              Approve / Reject
                                                     |
                                           GrantIssued (scoped)
                                                     |
                                            Provisioning Workspace
                                                     |
                                        Running -> Stopped -> Released
```

建议 API：`GET /api/me`、`GET /api/pools`、`POST /api/requests`、`GET /api/requests`、`POST /api/requests/{id}/approve`、`POST /api/requests/{id}/reject`、`GET /api/workspaces`。接口以真实权限验证和审计日志为前提，且对重试/重复操作保证幂等。

---

## 5. 三层存储架构

### 5.1 第一层：NAS Persistent Home（长期保存）

- 每个用户拥有持久 NAS 目录，由独立用户存储控制器分配与管理。
- Workspace 在 Pod 内统一挂载到 `/home/coder`（或未来统一的 `/home/<username>`；二者选一个并固定），设置 `HOME` 和对应的容器用户。
- Home 保存项目代码、Shell/IDE 配置、个人重要文件和可复现的环境清单。
- NAS 的共享模型、数据集单独挂载为只读，例如 `/mnt/models`、`/mnt/datasets`。
- **不能让 Coder Terraform 负责销毁用户 Home PVC**。Coder Stop/Delete 操作只影响计算资源或该 Workspace 的临时资源，独立 Home 必须保留。
- Home PVC 的逻辑容量不自动等于 NAS 服务端硬配额。需确认 NAS 能否对用户目录实施真实限制。
- NFS ACL/UID/GID 与容器内身份必须统一设计；不要让所有用户使用相同 UID 且认为 Namespace 就能隔离 NFS 文件。
- NAS 需要快照、备份、恢复演练。NAS 是权威副本，不等于它天然有备份。

### 5.2 第二层：Node Shared Cache（持久、可淘汰）

- 每个 Worker 的数据 SSD 目录如 `/data/cache/models`、`/data/cache/datasets`。
- 同节点不同 Pod 共享**不可变、带版本或内容校验**的模型和数据缓存。
- Pod 停止/删除：缓存**继续保留**；缓存只有在空间水位或管理员策略触发时淘汰。
- 缓存未命中时按需从 NAS 拷贝或读取；不要求将 NAS 上全部数据预复制到全部 Worker。
- 使用可信 Node Cache Manager（可选 DaemonSet）完成下载、原子发布、校验、引用计数/租约、LRU 近似淘汰；用户只读访问缓存，不能直接控制宿主机任意目录。
- 第一阶段先做**管理员预热 + 只读缓存**，不必一开始开发数据感知调度器。

### 5.3 第三层：Ephemeral Scratch（临时）

- Pod 内标准路径：`/scratch`，明确映射到 Worker 的**数据 SSD**，不能误写满约 512 GB 系统盘。
- 放置数据预处理结果、临时 Checkpoint、运行时缓存等可丢失内容。
- Pod 删除或正常停止后按政策回收；需要长期保存的结果必须先同步到 NAS。
- 可评估 local PV / 本地卷供应器，但要验收**实际容量硬限制、目录隔离、节点绑定、删除后清理与重建行为**。
- 不把“在 Pod 中声明 `emptyDir`”当作已经实现数据 SSD 定向落盘；必须验证 Kubelet 所用文件系统。

### 5.4 Workspace 生命周期规范

| 操作 | NAS Home | SSD Shared Cache | Scratch |
|---|---|---|---|
| Start | 挂载原 Home | 命中则复用 | 新建 |
| Stop | 保留 | 保留 | 回收或按明确策略处理 |
| Delete | **保留** | 保留 | 回收 |
| 在其他 Worker 启动 | 挂载相同 Home | 目标节点命中或重新缓存 | 新建 |
| 节点 SSD 故障 | 用户权威文件不受该 SSD 故障直接影响 | 允许重建 | 临时数据可能丢失 |
| NAS 故障 | 依赖 Home 的应用可能无法正常读写 | 命中部分可读取，但不可替代持久存储 | 本地运算可能继续，结果需后续安全保存 |

建议将高频缓存迁移至 `/scratch` 或受控 Cache，例如 `TMPDIR`、`PIP_CACHE_DIR`；注意不要错误地把凭据、用户配置与重要 IDE 状态一起转到可丢失 Scratch。

---

## 6. 网络、远程访问与训练扩展

- **实验室内访问**：用户浏览器走 Coder HTTPS；本地 VS Code/SSH 通过 Coder CLI 连接 Workspace Agent，优先 P2P，失败可由 Coder 内置 Relay 中转。
- **校外访问**：优先校园批准的 VPN；若开放 HTTPS，则只发布受控的 Coder 网关和必要的 Web App 域名/证书，不向公网开放 GPU Worker 的 22 端口或 K8s API。
- **K8s Pod 与 Pod**：依赖 CNI 和 NetworkPolicy；用户是否拥有同一 Coder 账户不会自动赋予不同 Pod 互访权限。允许同一训练 Job 的 Pod 按需通信，默认限制跨用户访问。
- **分布式训练**：训练 Pod 的 NCCL/DDP 数据流量不经过 Coder；后续可采用 K8s Job、Kubeflow Training Operator/KubeRay（按实际工作负载选择），资源拥塞后再引入 Kueue/Volcano。
- **带宽**：计算节点 10GbE 单向理论约 1.25 GB/s，NAS 25GbE 约 3.125 GB/s；需测量 Pod-to-Pod、NAS 并发读和 NCCL 实际吞吐。CNI、链路、磁盘阵列和协议都可能成为瓶颈。

---

## 7. 开发者 / AI Agent 如何在控制节点上工作

**目标**：让编程 Agent 能够读到真实集群状态、生成配置、运行安全的部署检查，并协助迭代；同时避免它误删 PV、误停训练或误改 HA 控制平面。

### 7.1 推荐工作方式

1. 选一台稳定控制节点作为**操作入口**（示例：`control-01`），使用普通 Linux 用户和自己的 Git 工作目录；不要用 etcd 数据目录或 root Home 作为开发目录。
2. 在这台机器安装 `git`、`kubectl`、`helm`、Coder CLI、Go、Node 工具链及选定的 Agent CLI；Agent 进程作为**普通用户**运行。
3. kubeconfig 采用分权：日常查询使用只读账号；安装/更新业务组件用**指定 Namespace 范围**的部署身份；确需集群级变更时由管理员临时执行。
4. Git 仓库是**期望状态的权威来源**；变更先写 YAML、Helm values、Terraform 和测试，再执行 `helm template`、`kubectl diff`、`kubectl apply --dry-run=server` 等检查。
5. 把集群操作拆为 `plan → review → apply → verify → rollback`，每一步留下变更记录和回滚点。Secret、Token、NAS 管理员凭据不能粘到 Agent Prompt 或提交 Git。
6. **严禁 Agent 无确认地运行** `kubectl delete namespace`、`helm uninstall`、`kubeadm reset`、`etcdctl del`、删除 PVC/PV、修改 NAS 配额或清空节点缓存等高风险操作。
7. 对 Control Plane 升级、CNI 更换、etcd 恢复、GPU 节点退群、NFS 重配置等操作执行人工审查，并优先在试点环境验证。

**补充**：不建议把“AI Agent 直接在 Master 上运行”当作技术必要条件。你也可以从自己的 Mac 通过 SSH 进入安全的管理工作站，或者将编译/测试任务放在普通 CPU Worker；Control Plane 只承担必要的管理职责。

### 7.2 建议 Git 仓库布局

```text
lab-infra/
├── docs/
│   ├── architecture.md
│   ├── access-control.md
│   ├── storage.md
│   ├── runbooks/
│   └── decisions/
├── clusters/
│   ├── pilot/
│   └── production/
├── helm-values/
│   ├── coder/
│   ├── ingress/
│   └── monitoring/
├── coder-templates/
│   ├── modules/
│   ├── lab-cpu-dev/
│   ├── lab-gpu-dev/
│   └── lab-premium-gpu/
├── images/
│   ├── base-cpu/
│   └── base-cuda/
├── services/
│   ├── lab-api/
│   ├── policy-controller/
│   └── node-cache-manager/
├── deploy/
│   ├── namespaces/
│   ├── rbac/
│   ├── policies/
│   ├── quotas/
│   ├── storage/
│   └── observability/
├── scripts/
│   ├── readonly-checks/
│   └── smoke-tests/
└── README.md
```

### 7.3 Agent 工作约定（可贴进仓库的 `AGENTS.md`）

```markdown
# Lab Infra Agent Rules

- This repository is the source of truth for lab infrastructure.
- Use pinned Helm chart/image versions. Never use `latest` in production.
- Always inspect current cluster state before suggesting changes.
- Produce a plan and a diff first; do not mutate the cluster without approval.
- Prefer Terraform templates / official Coder APIs over forking Coder.
- Do not use cluster-admin credentials for routine work.
- Never expose secrets, kubeconfigs, personal Home data or NAS credentials.
- Never delete PVC/PV, namespaces, etcd data, or user files without explicit human review.
- Before applying: validate manifests, RBAC, resource limits and rollback path.
- After applying: verify Pods, services, auth, resource quotas, storage and SSH.
- Document all changes and how to revert them.
```

---

## 8. 分阶段实施计划与验收标准

| Phase | 主要任务 | 必须完成的验收 |
|---|---|---|
| **0. Inventory & Guardrails** | 节点盘点、NAS 权限、网段/DNS、证书、Git、Kubeconfig 分权与 Agent 规则 | 能读集群状态；不能使用普通 Agent 账户删除系统资源；有备份清单 |
| **1. K8s Foundation** | HA Control Plane（或先试点再扩到三 CP）、CNI、CSI、Node Labels、GPU Plugin、Ingress | Node Ready；一台控制节点故障后 API 仍可用（当 HA 完成时）；测试 Pod 跨节点连通 |
| **2. Original Coder** | PostgreSQL、Coder Community Helm 单副本、内部 HTTPS、基础 K8s Template | 两用户分别创建 CPU Workspace，Web / SSH / VS Code 正常 |
| **3. Developer Experience** | CUDA 镜像、整卡 GPU、JupyterLab、code-server、启动脚本 | `nvidia-smi` 可见正确 GPU；JupyterLab 能打开，Stop 后 GPU 被释放 |
| **4. Storage Integration** | NAS 用户 Home、共享只读数据集、SSD Cache、Local Scratch | Delete 不删 Home；跨 Worker 仍能看到代码；Scratch 真正写在数据 SSD；缓存可复用 |
| **5. Access Control** | Lab API、用户角色、Quota、审批、强制 Admission、审计 | Basic 用户通过 Web、CLI、Coder API 越权创建 Premium GPU 均被拒绝 |
| **6. Unified Portal** | Dashboard、资源状态、申请单、审批、Workspace 入口 | 普通用户不需要接触 `kubectl`，从 Portal 完成申请和连接 |
| **7. Operations & Training** | Grafana/Prometheus/DCGM、备份恢复、校外访问、Training Job | 管理员能定位资源占用；NAS/DB 恢复演练通过；多机 DDP 通信验证通过 |

### 8.1 初期推荐最小范围（MVP）

- 先用 **1 个稳定 CPU 平台节点 + 少量 GPU Worker** 跑通可访问的原版 Coder，然后根据计划完善 3 Control Plane；若 HA 已具备，则直接部署到 HA 集群。
- 先上线 `lab-cpu-dev` 和受控的 `lab-gpu-dev`，GPU 整卡独占。
- NAS Home + JupyterLab + VS Code SSH + Stop/Start/Delete 生命周期必须先跑通。
- 一开始**不开放任何普通用户可绕过审批直接创建 Premium GPU 的路径**。
- Node Cache Manager 可从只读预热脚本开始，不需要首月就写调度器插件。

### 8.2 核心验收检查（必须写成可复现脚本）

1. 同一用户在不同 Worker 创建或重建 Workspace，Home 文件一致。
2. 删除 Workspace 不删除 Home PVC / NAS 数据。
3. 停止 GPU Workspace 后资源计数释放；第二人能申请同一 GPU 卡资源。
4. 资源池分类正确；Premium GPU 不受不具授权的 Pod 使用。
5. 未授权用户不能读取其他 Home 的 NAS 数据（测试 POSIX/NFS 权限与容器 UID/GID）。
6. JupyterLab 和 Web Terminal 只允许被授权用户访问。
7. 计算任务中途网络断连不会因 Coder Web 暂时不可用就被自动删除。
8. Scratch 写入实际 SSD，而非操作系统 512 GB 盘；容量约束、超限行为经过实测。
9. 模型缓存第二次启动命中时不会再完整从 NAS 拷贝。
10. 高权限变更有操作日志、人工审批和回滚方法。

---

## 9. 需要提前防范的风险

| 风险 | 后果 | 控制策略 |
|---|---|---|
| Coder Community 没有所需高级模板权限 | 用户绕过 Portal 直接申请 Premium GPU | 强制 Admission + 可信授权；完成前关闭自助 Premium 模板 |
| 只配置 Node Taint | 可被自定义 Pod `tolerations` 绕过 | 在受控创建路径做服务端准入 |
| Provisioner 共用一个 ServiceAccount | 审批时难辨真正的学生身份 | 绑定可验证的 Workspace 用户、规格及 Grant，不能相信自填 Label |
| Home 在 NFS 上且用户 UID 相同 | 可能发生跨用户读取 | 统一 UID/GID 策略、NAS 服务端 ACL、只读公共卷、限制特权 Pod |
| Coder 删除 Workspace 时删除 PVC | 丢失用户个人数据 | Home PVC 独立管理，禁止模板拥有删除权 |
| `emptyDir` 实际落到系统盘 | 512 GB 系统 SSD 被写满 | 明确本地卷、数据 SSD 挂载与容量验收 |
| Cache 允许用户直接写 | 公共模型被污染 | 可信管理器、不可变版本、校验、只读挂载 |
| 单实例 PostgreSQL / NAS 故障 | Coder 不可用或 Home I/O 阻塞 | 定期备份、快照和恢复演练；后续按需扩容 HA |
| Agent 持有永久 cluster-admin | 误操作波及整个实验室 | 最小权限、只读默认、人工审批、Git 变更记录 |
| 直接 Fork Coder | 上游升级困难、回归成本高 | 模板/API 优先，必要时单独评估 Fork |

---

## 10. 可以马上执行的第一批任务

**只读检查（在授权的管理终端运行）：**

```bash
kubectl get nodes -o wide
kubectl get pods -A -o wide
kubectl get storageclass
kubectl get pv,pvc -A
kubectl get namespaces
kubectl get daemonsets -A
helm list -A
```

**随后提交给 Agent 的第一张任务卡：**

```text
Goal: Deploy an unmodified Coder Community pilot on our Kubernetes cluster.
Constraints:
- Do not change etcd, CNI, kubeadm configuration or existing user data.
- Do not use cluster-admin for routine provisioning.
- Do not change or delete existing PV/PVC.
- Use pinned versions and the official Coder Helm chart.
- Keep workspaces on worker nodes; preserve control-plane taints.
- Start with CPU workspace and no privileged/hostPath access.
Required outputs:
1) inventory report and unresolved prerequisites;
2) architecture/diff of proposed manifests;
3) Helm values and Terraform template in Git;
4) rollback instructions;
5) smoke tests for Web, SSH and VS Code;
6) explicit request for human approval before applying.
```

**实际部署批次建议：**

1. 单独测试 Namespace、受控 PostgreSQL、Coder Helm 单副本。
2. 确认 `CODER_ACCESS_URL`、DNS/TLS 和反向代理 WebSocket 可达。
3. 发布 CPU Workspace 模板，验证 CLI SSH 与 VS Code。
4. 发布 GPU Workspace 模板，验证整卡独占和 Stop 释放。
5. 添加 JupyterLab `coder_app` 和自定义镜像。
6. 再接 NAS Home、SSD Cache/Scratch。
7. 最后引入自研角色、审批、Admission 和 Portal。

**不要反过来**先自研完整 Portal，再开始验证原版 Coder 是否能稳定创建 Workspace。

---

## 11. 架构决策记录（ADR）

| 决策编号 | 结论 | 原因 |
|---|---|---|
| ADR-001 | 原版 Coder Community，不主动 Fork | 保留成熟的开发环境连接与升级能力 |
| ADR-002 | 三控制平面 K8s HA，Coder 初期单副本 | 优先提高集群管理的可靠性 |
| ADR-003 | 首期 GPU 整卡独占 | 避免共享 GPU 组件的复杂性与隔离风险 |
| ADR-004 | 用户等级与管理员权限分离 | 申请 Premium GPU 不等于拥有集群管理员权限 |
| ADR-005 | 权限审批强制下沉到受信任后端/准入层 | 防止绕过 Portal、API 或模板参数越权 |
| ADR-006 | Home 以 NAS 为权威副本，独立于 Workspace | 保证跨 Worker 重建时用户文件可用 |
| ADR-007 | SSD Cache 跨 Pod 复用、Scratch 临时回收 | 降低 NAS 重复流量，同时利用本地 SSD |
| ADR-008 | 管理 Agent 默认最小权限，变更经过评审 | 避免自动化误操作损害生产集群 |
| ADR-009 | 多机训练后期以独立 Job 机制实现 | Coder 管开发环境，不负责替代训练作业编排 |

---

## 12. 官方参考资料（部署时以对应版本文档为准）

- Coder：Kubernetes 安装、Helm 与 PostgreSQL  
  https://coder.com/docs/install/server/kubernetes
- Coder：官方 Kubernetes Template  
  https://registry.coder.com/templates/kubernetes
- Coder：SSH、VS Code、Web Terminal、JupyterLab 连接方式  
  https://coder.com/docs/user-guides/workspace-access
- Coder：将 JupyterLab 注册为 `coder_app`  
  https://coder.com/docs/admin/templates/extending-templates/web-ides
- Coder：资源生命周期与持久化  
  https://coder.com/docs/admin/templates/extending-templates/resource-persistence
- Coder：用户组与角色功能的版本边界  
  https://coder.com/docs/admin/users/groups-roles
- Kubernetes：kubeadm 高可用控制平面  
  https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/high-availability/
- Kubernetes：ResourceQuota  
  https://kubernetes.io/docs/concepts/policy/resource-quotas/
- Kubernetes：NetworkPolicy  
  https://kubernetes.io/docs/concepts/services-networking/network-policies/
- Kubernetes：NVIDIA GPU Device Plugin  
  https://github.com/NVIDIA/k8s-device-plugin

---

## 13. 当前最重要的里程碑

**Milestone 1：** 在 GPU Worker 集群上创建一个 CPU/CUDA 工作空间；用户可通过 Coder Web 启动、停止，使用 SSH / VS Code / JupyterLab；NAS Home 在重新创建 Pod 后完整保留。

只有当这个闭环稳定后，再建设 Lab API 与高级资源审批；只有当强制权限与存储安全得到验证后，才让全体实验室同学使用。

> **一句话原则**：Coder 管开发体验，Kubernetes 管资源和运行，Lab API 管审批授权，NAS 管权威数据，节点 SSD 管性能；管理 Agent 辅助实施，但不替代安全边界与人工审核。
