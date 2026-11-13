# Coder 试点现状梳理

核对时间：2026-11-13 21:09，新加坡时间。

本次读取现有交接文档、定制代码、活动模板导出，并对集群做了只读核对。权限和存储的两份新需求文档尚未提供，按用户要求留待后续；本文只记录现状，不将既有实现当作新需求。未修改线上配置、重启服务或创建测试工作区。

## 集群与临时存储位置

| 节点 | 地址 | 当前职责 | 本次核对 |
| --- | --- | --- | --- |
| lab-control-01 | 10.0.0.179 | Kubernetes 控制面、Coder、Coder PostgreSQL、临时 NFS 后端 | Ready |
| lab-t4-01 | 10.0.0.213 | 计算节点，两张 Tesla T4 | Ready，GPU 可分配数量为 2 |
| lab-t4-02 | 10.0.0.110 | 计算节点，两张 Tesla T4 | Ready，GPU 可分配数量为 2 |

三个节点运行 Kubernetes v1.36.6，节点系统为 Linux amd64。当前操作位置实际是控制节点。用户提到先借用一台节点充当 NAS；按当前挂载和 PV 配置，承担这一角色的是 **lab-control-01 控制节点**。

控制节点 `/data` 来自 `/dev/sda1`，约 931.5 GiB，ext4，挂载选项包含 `prjquota`。NFS 服务处于 active，监听 `10.0.0.179:2049`。两台计算节点的 NFS CSI Pod 均 Ready，驱动为 `nfs.csi.k8s.io`，`fsGroupPolicy=None`。

两台计算节点另有数据 SSD，当前遥测分别报告约 1.72 TiB 和 915.8 GiB 的文件系统容量。现有模板的 `/scratch` 使用系统 SSD 上的 `emptyDir`，尚未接入这些数据 SSD。

## Coder 当前运行情况

- 实际运行版本为 `v2.38.7+lab.local.password`，通过运行中容器内的版本命令核对。
- Coder、PostgreSQL、预览 DNS 位于 `lab-coder-pilot`，本次核对均为一个 Ready 副本。
- Coder 工作区位于 `lab-coder-pilot-ws`。核对时该 Namespace 没有运行中的 Deployment 或 Pod；这不代表数据库中没有已停止或构建失败的工作区。
- 三个节点的遥测进程均 Ready，GPU 采样显示共四张 T4，当时均未分配。
- 入口为 `https://coder.lab.internal`。用户名登录、浏览器终端、SSH、VS Code、JupyterLab、应用预览的交互验收已有历史记录，本次未重新执行这些交互测试。

## 已有改动与边界

| 范围 | 已有实现 | 主要代码入口 |
| --- | --- | --- |
| 本地账号 | 用户名与密码登录；管理员建号可省略邮箱；密码长度 5–64 字符 | `source/deploy/coder-pilot/cluster-dashboard/local-accounts.patch`、`password-length.patch` |
| 资源看板 | 登录后查看节点 CPU、内存、GPU 分配和用量、磁盘容量；同源 API 使用 Coder 身份验证 | `source/deploy/coder-pilot/cluster-dashboard/src/`、`collector/`、`integrate.py` |
| 工作区 | 按需选择 CPU、内存、GPU、节点和 scratch；工作区限制在计算节点 | `source/deploy/coder-pilot/workspace/main.tf` |
| 个人持久环境 | `personal_homes` 以不可变 Coder 账号 UUID 映射 PVC 和 POSIX UID/GID；挂载到 `/home/<用户名>`；缺少绑定时拒绝启动 | 同上；`persistent-home-policy.yaml` |
| 数据保护 | 个人 PV 使用 Retain；模板管理计算资源，停止或删除工作区时保留个人卷；公共数据、模型卷只读挂载 | 同上；`source/scripts/storage/` |
| 工作区网络 | 同账号工作区通过 Service DNS 与网络策略进行 TCP 通信；按账号区分策略 | `source/deploy/coder-pilot/workspace-peers.py` |
| 浏览器应用 | VS Code、JupyterLab 按所有者访问；启用试点浏览器入口时，子域应用预览强制所有者权限，禁止修改端口共享 | `workspace/main.tf`、`cluster-dashboard/integrate.py` |
| NFS 配额 | 管理工具准备 ext4 project quota、身份登记、NFS 导出和静态 PV/PVC，提供越限与隔离验收工具 | `source/scripts/storage/`、`source/deploy/storage/` |

表中的 `source/` 路径均相对于 `snapshot-2026-11-13/`。

当前定制集中在登录方式、工作区、网络、看板和存储工具。尚不能据此认定已经完成新的角色分级、资源额度或审批规则；这些规则待两份需求文档提供后再逐项比对。

## 当前个人卷与账号开通流程

活动模板归档共有 10 个模板，每个 `personal_homes` 均配置了两个账号绑定，对应 `home` 和 `home-rollout-member`。

本次从集群读回这两个 PVC 均为 Bound，声明容量各 **32 MiB**，属于试点验证容量。`datasets` 和 `models` 两个共享 PVC 也均为 Bound，各声明 64 MiB；PV 配置了只读 CSI、`ro` 挂载和 Retain。PV/PVC 声明容量不能替代服务端实际配额检查。

当前试点个人卷指向 `/data/lab-storage-compute-acceptance/` 下的合成身份目录；另一套独立存储试点位于 `/data/lab-storage-workspace-pilot/`，集群中也保留着其单独 Namespace 下的卷。后续开通真实用户与迁移 NAS 时，需要分别盘点这些试点绑定，不能仅按目录名推断归属。

当前建号与存储开通尚未形成自动流程：管理员需要准备后端目录和硬配额、PV/PVC，更新各模板的 `personal_homes`，并同步对应账号的工作区网络策略。交接记录记载一个已有账号曾因缺少个人卷绑定而未能启动。

## 下一阶段需要处理的事项

1. **Coder 数据库持久化。** 线上 PostgreSQL 的数据卷仍为 `emptyDir`。数据库 Pod 被删除或替换时，当前卷不会保留账号、模板、工作区和 Terraform 状态。已有逻辑备份，但仍需完成持久卷接入与恢复核对。
2. **运行文件可重建。** Coder 和节点遥测的运行文件仍依赖临时卷中的手工填充。Pod 重建后需要按版本包补齐，应后续打包为可重建镜像。
3. **自动开通个人卷。** 建号后自动建立账号 UUID、POSIX 身份、存储配额和 PVC 的绑定，并处理失败重试及网络策略同步。
4. **正式存储容量与 NAS 接入。** 当前 32 MiB 个人卷用于试点。后续须按新需求确定容量、扩容、备份、停用与迁移方式，保留身份绑定和数据。
5. **独立 SSD scratch。** 当前 scratch 使用系统盘，需另行验证数据 SSD 上的容量约束与回收方式。现有 `emptyDir.sizeLimit` 由 kubelet 检测并可能触发驱逐，与 NFS 写入越限返回 `EDQUOT` 的机制不同。
6. **需求补齐后的权限比对。** 等待权限和存储文档，明确各类账号可见、可用、可修改的范围，再确定 Coder 服务端、模板及存储工具各自承担的检查。
7. **既有待验收项。** 四卡跨节点训练，以及 Kubernetes Terraform provider 创建超时后的状态处理，仍在原交接待办中。

上述顺序是基于本次现状的建议，最终功能范围以用户后续提供的需求为准。

## 本地目录与保留说明

当前目录是一份约 15 GB 的交接归档，**尚不是 Git 工作树**。`source/SOURCE-REVISION` 记录原项目提交 `95a376afa05f291c157015cb1b3fe59f963a2205`。本次对 `source/` 的 74 个文件逐一核对总清单中的 SHA-256，均通过。

| 路径 | 用途与本次处理 |
| --- | --- |
| `source/` | 定制补丁、部署模板、存储工具、手册；后续开发的重要入口，保留 |
| `coder-v2.38.7-lab-source.tar.gz` | 已应用定制补丁的完整 Coder 源码，保留；与构建器要求的固定上游归档需区分 |
| `templates/` | 活动模板版本和变量的导出，保留；JupyterLab 与其余模板的源码版本存在差别 |
| `cluster/` | 现有配置快照与线上二进制哈希，保留 |
| `backup/` | Coder PostgreSQL 逻辑备份，保留；不包含 NFS 中的用户文件 |
| `assets/` | 离线工具、provider、镜像与固定源码，保留；含不同目标架构，使用前需区分 |
| `releases/`、`server/` | 历史发布、运行包、验证及回滚材料，是体积的大头；后续按恢复依赖核对重复项后再精简 |
| `extra/`、校验清单 | 交接导出工具与完整性记录，保留 |

本次新增梳理文件与入口链接，未删除原始归档。原归档的回滚用途和校验关系仍完整。

## 验证范围

本次实际读回了节点、Coder 版本、相关服务与 Pod 状态、NFS PV/PVC、CSI 配置、遥测，以及本机磁盘挂载与服务状态。未读取或输出密码、Token 或私钥，未修改集群与存储配置。

NFS 硬配额越限、跨 UID 隔离、服务端只读和工作区重建后文件保留的通过结论来自既有验收记录。本次仅确认当前配置和挂载；未重新执行写入验收，也未取得管理员权限读取内核配额 enforcement 与有效 NFS 导出详情。

本机环境变量中的代理会影响默认的集群 API 访问。本次仅在只读查询进程中移除代理变量后连通，未修改全局代理设置或 kubeconfig。

现有依据：[原交接](../../snapshot-2026-11-13/README.md)、[项目状态](../../snapshot-2026-11-13/source/docs/STATUS.md)、[Coder 手册](../../snapshot-2026-11-13/source/deploy/coder-pilot/README.md)、[存储手册](../../snapshot-2026-11-13/source/deploy/storage/README.md)、[NFS 接入](../../snapshot-2026-11-13/source/docs/NFS-PILOT-ACTIVATION.md)、[控制面规划](../../snapshot-2026-11-13/source/docs/CONTROL-PLANE-PLAN.md)。
