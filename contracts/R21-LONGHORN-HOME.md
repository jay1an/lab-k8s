# R21：Longhorn RWX Home 共识与接线边界

2026-11-24。用户已要求继续实施，明确快速开发/功能测试优先，不做额外 SHA256/树对齐/旧方案回退包；确认无用的旧产物可删除。新实现以本文件及 `docs/coordination/LONGHORN-HOME-DESIGN.md` 为准。

## 固定事实与模型

- **control `/data` 是当前临时 NAS**：10.0.0.179，`/dev/sda1`，UUID `885c6f80-ad07-4926-a066-46a997e380d8`。承载公共数据/模型/受控归档和 Longhorn 备份，**不放 Longhorn 副本**。真实 NAS 到货后换共享/备份目标，不搬用户 SSD Home。
- **计算 `/data` 是虚拟磁盘后端**：t4-01 10.0.0.213，UUID `e69ede81-81a1-4cd4-84e8-53b8fd58148c`；t4-02 10.0.0.110，UUID `c3e7aa37-0c6a-4b76-85f3-e8c98eb691c6`，两者本次均 `/dev/sdb1` ext4。只在已核验挂载内使用 `/data/longhorn` 新专用目录，系统盘全部排除；挂载丢失不回退根盘。
- 当前三节点 Ubuntu 24.04.5 amd64，Kubernetes 已记录 v1.36.6。实测计算节点 eno1 为1Gbps，图中的10G/25G是目标。
- 每用户一个 Filesystem PVC，StorageClass **`lab-home-longhorn`**，CSI **`driver.longhorn.io`**，**RWX**。首期 `numberOfReplicas=1`、`dataLocality=disabled`、Retain、允许扩容、100%超分配比例/25%最小剩余作为试点配置。W1确认所选版本真实参数后交小handoff。
- 副本/引擎/share-manager 的数据面限制在计算节点。Longhorn RWX 经 share-manager NFSv4.1；日常 Home 不经 control，**备份因 control 暂代 NAS 会到 control**。
- Namespace/claim 延用现有 owner UUID 命名：`coder-u-<uuid>`、`home-<uuid32>`。PVC独立于workspace，不能 ownerReference 到Pod/Deployment/workspace或因停止/删除一个workspace而删除/强制detach。
- `/home/<linux_username>` 沿用现有短合法用户名；过长/特殊名字登记唯一短别名，禁止直接截断碰撞。显示名变化不自动迁移路径；UID/GID与不可变Coder UUID保持稳定。
- Home与原个人SSD合一，多个本人workspace共用一份容量；不另发 `/work`、不再开发Scratch。Pod临时空间限制继续保留。

## W2先交的小契约

W2拥有 `contracts/r21/` 精确JSON/样例/内部回报说明；首先交最小提交，W3/W4消费，不等整个后端完成。复用现有Home/申请审批端点，尽量增量添加：

- `backend.kind=longhorn`，明确namespace/claim/StorageClass/RWX/CSI卷标识/实际容量/UID/GID/短用户名；旧project id对该后端不必填，不再要求NFS目录导出证明。
- 请求/批准容量与实际PVC/文件系统观测分开；Used未知为null。Longhorn含快照的物理占用不能当用户已用文件字节。
- NamespaceReady先建立，再开通PVC/受控初始化，确认实际绑定/身份/可用容量后HomeReady；不能因Home尚未Ready而阻止它所需的Namespace/PVC创建。
- 同owner一份Home，配置/重试幂等；扩容仅增大且观测完成后成功；非本人操作拒绝。普通workspace不能自带owner/UID/PVC替换授权结果。
- 备份提供立即备份、自动备份选择、排队/进行/成功/失败和上次成功完成时间；失败/开始不刷新成功时间。统一后端观测模型，由W3适配所选Longhorn版本。
- 首期策略建议：快照6小时/8份、备份4小时/约84恢复点、停用卷也能定期备份；标准Longhorn任务实现，不另造文件同步器。目标未接好明确未配置，不能虚构成功。

## 快速验收

先用两用户不同小容量PVC做隔离试点（建议1Gi/2Gi仅为测试值，不修改现有真实审批额度）：本人两个节点同时读写同盘、其它用户不能挂/读、停一个workspace另一个仍用、重建保文件、真实写满及扩容后继续写、备份失败不更新成功时间、从control备份恢复新卷。

开发阶段用临时库/HTTP/现有K8s客户端替身做目标测试；部署后由用户与统筹验真实CSI/权限/容量/连接。保留CPU启动停止/账本的一条必要回归，不重跑旧认证/GPU全矩阵、不因无SHA文件判失败。正常包管理器/OCI/Longhorn自身校验保持默认，不另加人工校验流程。

## 工作与操作边界

W1只负责下载（缓存→可信国内镜像→官方直连→必要时 `10.0.0.180:7890`），总≤5,000,000B/s、串行队列和中央 `target/image-download.lock`。W2/W3/W4/W5复用现有工具/依赖，不各自后台下载；新依赖缺项交W1。

所有worker沿用各自工作树，只改所属目录，不自动发消息/开worker，不sudo/SSH/真实集群写/读取真实Secret或用户文件。镜像/依赖可由W1下载到自有目录；主机安装、Longhorn部署、NFS导出和真实存储删除留用户终端与统筹。无用旧生成包可清，不把账号数据库、镜像缓存、未识别个人文件当垃圾。
