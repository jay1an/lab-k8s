# Longhorn 个人 Home 方案评估

2026-11-24，新加坡时间。用户提出将原 NAS Home 与个人 SSD 空间合一，采用 Longhorn；随后明确**保留本人多个工作区跨节点共享，个人 Home 按 RWX 设计**。这是设计调整，未部署或迁移；容量、版本和具体安装范围仍需形成试点计划。

## 已确认的方向

| 项目 | 设计 |
| --- | --- |
| 个人空间 | 每用户一个独立 Longhorn Filesystem PVC，RWX，共用一份容量 |
| 挂载 | `/home/<linux_username>`，沿用现有短用户名；不强制 `/home/coder` |
| SSD 范围 | 仅两计算节点已核验的 `/data` SSD，新专用目录建议 `/data/longhorn`；系统盘、control 数据盘不作副本盘 |
| 副本 | 首期单副本是试点建议，不承诺节点/磁盘故障高可用 |
| 卷管理 | Retain、可申请扩容；PVC 不由任一 workspace/Pod 的删除流程持有或删除 |
| NAS | 公共数据/模型、受控归档、Longhorn 备份；不加入 Kubernetes |
| 临时 NAS | 真 NAS 未到时可另行评估 control 专用备份目录，保留现有 Home/NFS/数据库 |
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

## 实施顺序与旧方案处置

1. 固定新契约与兼容版本，盘点镜像/节点前置，复用缓存，后续下载仍国内源优先、总5MB/s、代理最后选择；不先跑旧安装命令。
2. 隔离 Longhorn 试点，只注册计算 `/data` 专用目录，先创建两用户不同小容量 RWX PVC，不改现有 Home。容量是试点待批准值，不伪造 Ready。
3. 验证本人两节点同时读写、用户隔离、停止其中一个工作区、重新启动/换节点保留数据、实际写满/扩容、单副本故障表现；容量边界验卷文件系统无空间，而不是旧 project-quota EDQUOT。
4. 接 NAS 或受批准的 control 临时备份目标，验手动/定时/停用卷备份及从备份恢复新卷。
5. 按用户停止其所有写入工作区，保 UID/GID/权限/ACL/链接复制旧 Home，校验后切换该用户存储绑定。旧 NFS Home 保留用于回退；后续确认稳定后再退旧逻辑，不直接删文件。

现有权限审批、资源账本、UID 登记、owner 绑定与中文门户可复用，存储执行后端/模板挂载/备份适配 Longhorn。旧 R20E 维护执行链路的 W5 合成验收已通过，保留成果；**该旧目录 NFS/project-quota 路线暂停，不继续安装、备份写入、改 fstab 或 tune2fs**。所有 worker 当前暂停，后续按新方案另给明确任务及依赖；本次未 root、未下载安装、未部署或迁移。
