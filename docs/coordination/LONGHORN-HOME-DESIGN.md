# Longhorn 个人 Home 方案评估

2026-11-24，新加坡时间。用户提出将原 NAS Home 与个人 SSD 空间合一，采用 Longhorn；随后明确**保留本人多个工作区跨节点共享，个人 Home 按 RWX 设计**。用户随后要求继续开发，旧数据无需回退、无用旧产物可删，取消额外SHA校验流程；当前进入R21并行开发，尚未部署或迁移，容量/版本及实际安装范围由试点材料确定。

## 已确认的方向

| 项目 | 设计 |
| --- | --- |
| 个人空间 | 每用户一个独立 Longhorn Filesystem PVC，RWX，共用一份容量 |
| 挂载 | `/home/<linux_username>`，沿用现有短用户名；不强制 `/home/coder` |
| SSD 范围 | 仅两计算节点已核验的 `/data` SSD，新专用目录建议 `/data/longhorn`；系统盘、control 数据盘不作副本盘 |
| 副本 | 首期单副本是试点建议，不承诺节点/磁盘故障高可用 |
| 卷管理 | Retain、可申请扩容；PVC 不由任一 workspace/Pod 的删除流程持有或删除 |
| NAS | 公共数据/模型、受控归档、Longhorn 备份；不加入 Kubernetes |
| 临时 NAS | 用户已确认：control 的 `/data` 继续作临时 NAS，提供公共存储与备份；不作 Longhorn 副本盘 |
| Scratch | 暂不提供业务 Scratch；Pod `/tmp`、日志及 ephemeral-storage 约束保留 |

Longhorn 普通 RWX 由 share-manager 的 NFSv4.1 服务提供，并非让多个节点各自挂写同一 ext4 块设备。数据在 SSD；NAS 不承担这些日常读写。[官方 RWX 说明](https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/rwx-volumes/)

某一工作区停止只释放自己的计算资源/客户端挂载，其它工作区继续用同一 Home；不强制 detach 整个用户卷。共享同一文件的冲突仍需应用协调，VS Code/Jupyter 运行状态与缓存按 workspace 隔开，同一 Conda 环境避免并发修改。RWO 仅允许一个节点读写，不能满足本次已确认的跨节点共享。[Kubernetes 访问模式](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#access-modes)

## 用户名与所有权

- 现有合法、短的登录名直接复用，例如 `jay1an` → Linux 用户 `jay1an`、Home `/home/jay1an`。原模板已使用账号名生成 Home，继续该行为，不使用长 UUID 作为可见用户名。
- 特殊/过长账号采用管理员登记的短唯一 Linux 别名，不直接截断造成重名。别名创建时固定；改显示名或登录名不自动移动 Home，避免 Conda 等绝对路径失效。
- 后台所有权继续按不可变 Coder UUID、登记 UID/GID 和 PVC 绑定；同一用户所有工作区身份一致。名字只作显示/路径，不作为授权依据。
- 延续准入、owner namespace/PVC 白名单、禁止改 UID/冒充 owner、跨用户网络限制。RWX 和 root_squash 均不能单独证明用户隔离；需实际验跨用户 PVC/文件及直连 NFS 拒绝。

## 参数评估与现场差异

- replicas=1、dataLocality=disabled、Retain、允许扩容可作试点起点。RWX 的 share-manager 放置也影响实际数据路径，不能只用 dataLocality 推断本地读性能。[数据位置](https://longhorn.io/docs/1.13.0/high-availability/data-locality/)
- storage overprovisioning=100%、minimum available=25% 可以保守起步，但后者是副本调度门槛，不是运行中所有写入的硬停止线。用户文档“85% 才限新申请”需与 25% 剩余口径统一，平台应提前预留快照/扩容/迁移空间。[容量设置](https://longhorn.io/docs/1.13.0/references/settings/)
- PVC 容量对应用户卷文件系统边界，平台按用户审批/记账；扩容需等实际完成再显示成功，不直接缩容。Longhorn 的物理副本/快照占用仍独立监控；不再为这条路线启用计算节点整盘 project quota。[扩容条件](https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/expansion/)
- 只给有标签的计算节点注册数据盘，禁用默认把根目录 `/var/lib/longhorn` 纳入数据盘的行为。初步优先核验能复用现有 ext4 `/data` 的 V1 路线及 iSCSI/NFS 客户端前置；最终固定与当前 Kubernetes 兼容的发行版，不因引用 1.13 文档就直接选定该版。[默认磁盘配置](https://longhorn.io/docs/1.13.0/nodes-and-volumes/nodes/default-disk-and-node-config/)、[安装要求](https://longhorn.io/docs/1.13.0/deploy/install/)
- 图中 10G/25G 是目标拓扑。现有两计算节点已观察到的是 eno1 1Gbps，远端 Home 性能需按现网试验，不能承诺本地 SSD 速度；见 `SSD-COMPUTE-FACTS-R16.md`。

## 备份和单副本边界

用户建议的快照每6小时/留8份、NAS 每4小时/约14天可作为初始策略；14天约84个定时恢复点，实际保留按选定版本的数量/无变化策略确定。开启 detached-volume recurring jobs 后验证停用工作区仍备份。快照仍在 SSD，不能替代 NAS；增量备份是块备份，不是 NAS 可直接浏览的 Home 目录。[定期快照和备份](https://longhorn.io/docs/1.13.0/snapshots-and-backups/scheduling-backups-and-snapshots/)

保留“立即备份、自动备份选择、上次成功完成时间、状态/失败原因”的门户需求；后端改接 Longhorn 实际备份结果，失败不覆盖上次成功时间。管理员默认保护策略与用户能否关闭须明确，不能静默改变之前的选择。最终要从 NAS 备份恢复出一个新卷验证，不能只看任务成功。

单副本所在节点宕机时 Home 可能不可用，SSD 永久损坏依赖有效备份恢复。RWX share-manager 本身也占用资源、可能短暂中断；停止一个 workspace 不应停止其它客户端。未接 UPS 的副本节点是断电风险来源，训练 checkpoint 和更高频保护按实际容忍度调整。

## 真NAS与新增服务器（R21H补充）

以下为后续设计，不表示已实现一键切换。**Longhorn上线后**Home保留在compute SSD；真NAS替换control的公共共享/备份职责，不迁Home/PVC，不加入Kubernetes。目前旧CPU工作区仍使用control NFS Home。

NAS流程：建公共/备份独立导出及权限→预复制公共数据与完整备份store→短窗口停相关写入/定时任务并补增量→改服务端共享/BackupTarget→受影响客户端重新挂载→新备份和恢复到新卷验证。采用稳定服务名和统一配置入口，但DNS改变不保证现有NFS挂载自动换服务器，公共共享客户端可能需重建Pod。改备份目标不自动搬旧恢复点，要复制完整store或保留旧目标至验证完成。Home日常I/O可与NAS切换分开，不承诺所有共享挂载全程无感。[官方备份目标](https://longhorn.io/docs/1.13.0/snapshots-and-backups/backup-and-restore/set-backup-target/)

新增服务器流程：固定IP/DNS/时间及兼容系统→containerd/kubelet、GPU驱动/设备插件、iSCSI/NFS客户端→受控kubeadm join→Ready及角色/GPU型号标签/采集器→管理员确认仅/data目标盘UUID并注册Longhorn容量→CPU/单GPU/存储探针通过后放行用户调度。纯计算节点可不贡献SSD，系统盘不默认纳入；新GPU仍受模板/pool/权限/配额控制。

前置/选择器满足后DaemonSet、资源观察、调度/卷管理可自动接管；网络发现机器不等于加入、驱动及磁盘确认完成。后续可做一次接入命令；一键纳管脚本尚未交付，本轮先完成Home/备份闭环。[Kubernetes节点加入](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/create-cluster-kubeadm/#join-nodes)、[GPU要求](https://kubernetes.io/docs/tasks/manage-gpus/scheduling-gpus/)、[Longhorn新节点磁盘](https://longhorn.io/docs/1.13.0/nodes-and-volumes/nodes/default-disk-and-node-config/)

## 实施顺序与旧方案处置

1. 固定新契约与兼容版本，盘点镜像/节点前置，复用缓存，后续下载仍国内源优先、总5MB/s、代理最后选择；不先跑旧安装命令。
2. 隔离 Longhorn 试点，只注册计算 `/data` 专用目录，先创建两用户不同小容量 RWX PVC，不改现有 Home。容量是试点待批准值，不伪造 Ready。
3. 验证本人两节点同时读写、用户隔离、停止其中一个工作区、重新启动/换节点保留数据、实际写满/扩容、单副本故障表现；容量边界验卷文件系统无空间，而不是旧 project-quota EDQUOT。
4. 接 NAS 或受批准的 control 临时备份目标，验手动/定时/停用卷备份及从备份恢复新卷。
5. 用户不要求旧数据回退；试点可直接创建新Longhorn Home，不强制全量迁移/回退包。确需文件选择性导入，已识别无用的旧实验卷/目录在新链路可用后清理；账号/权限数据库和未识别个人文件不作无差别删除。

现有权限审批、资源账本、UID 登记、owner 绑定与中文门户可复用，存储执行后端/模板挂载/备份适配 Longhorn。旧 R20E 维护执行链路的 W5 合成验收已通过，保留成果；**该旧目录 NFS/project-quota 路线暂停，不继续安装、备份写入、改 fstab 或 tune2fs**。R21派工见 `workers/ROUND21-LONGHORN.md`：W1–W4同时启动，W1版本/配置和W2小契约先交，W3/W4随后完成接线，W5等首条链路可运行再验。不新增worker，不再整包SHA/回退归档。W1可在自有目录准备依赖/镜像，国内源优先、必要时代理10.0.0.180:7890、总5MB/s；真实主机/集群变更仍由统筹和用户完成。
