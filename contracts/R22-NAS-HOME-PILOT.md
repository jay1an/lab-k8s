# R22：新 NAS 与真实 Longhorn Home 联调输入

2026-11-25，Asia/Singapore。本文件和 `deploy/platform/network-current.json` 覆盖旧地址/旧容量；不重跑R21已通过的修复和存储全矩阵。

## 当前事实

| 设备 | 地址 | 已核实链路 |
| --- | --- | --- |
| lab-control-01 | 192.168.1.205 | enp2s0，1Gbps |
| lab-t4-01 | 192.168.1.210 | ens11np0，25Gbps |
| lab-t4-02 | 192.168.1.211 | ens11np0，25Gbps |
| 外部NAS | 192.168.1.201 | 速率待网页确认 |

- LAN192.168.1.0/24，网关192.168.1.1。三K8s节点Ready；门户、IdP和应用域名指向control .205。NAS只网页管理，不加入K8s、不安装执行器、不索Shell。
- HOODBLUE/VolanStor6.2企业build6796、OS1.6；RAID60/nas卷已实际扩容，网页 **30000000 MB**。总约31.46TB/28.61TiB，可用约31.24TB/28.41TiB；未分配约8147832MB是推算值。不得继续使用25000000MB或旧字节数当现状，也不得从近似值伪造精确观测。
- NFSv4 `192.168.1.201:/nas`，v2/v3 `/nfs/nas`，NFSv4.1/TCP基础写/fsync/读/改名/删除已通过；不要重跑这一套。五子目录datasets/models/archive/longhorn-backup/platform-backup目前均99:99，普通UID/GID映射/跨用户隔离未验。
- 用户明确允许临时 `*(rw)` 联调，不自行改NAS规则。不能因此宣布用户隔离通过，不能将整棵nas或备份目录挂给workspace；正式用户数据开放前验证身份映射并限制工作区直接NFS RPC。
- 生产 BackupTarget **default** 仍为 `nfs://192.168.1.205:/data/lab-longhorn-backup`、available=true。本轮不替换default、不搬旧备份目录。旧两用户Home仍control NFS，各100GiB；保留旧NFS和10.0.0.179兼容地址/路由，旧PV和历史恢复URL都可能依赖它。
- Home目标仍是compute `/data/longhorn` 上的单副本RWX、Retain、可扩容卷；不开发scratch。system盘/control不放副本；NAS用于备份/公共数据/归档。R21U两个后端已上线、两轮真实观测通过；不要再重做旧UID/查询修复。

## 本轮方案与接线

1. 用户已明确批准并由统筹完成独立BackupTarget **nas-main** 的真实NAS备份/恢复。新namespace lab-longhorn-nas-test保留nas-source/nas-restored各1Gi，测试Pod已清；NAS URL为 `nfs://192.168.1.201:/nas/longhorn-backup?nfsOptions=vers=4.1,hard,timeo=600,retrans=2`。不得再次创建同名目标/重跑该试验；旧default与正式class仍未切。结果见COORDINATOR-R22-NAS-LIVE.md。
2. 现场CRD证明目标选择在 `Volume.spec.backupTargetName`；Backup.spec没有该字段。官方StorageClass支持 `parameters.backupTargetName`。只改Policy环境变量不能证明卷备份去了NAS。
3. W1先交测试class，选择nas-main。正式Home仍使用硬编码已验名称 **lab-home-longhorn**；其现有parameters无backupTargetName且不可直接patch。NAS恢复通过后，统筹可在明确发布步骤中保留全部PVC/PV、受控重建同名StorageClass以供新卷选择nas-main，或采用经验证的其它最小接线；不能擅自引入新class名称让Policy/Runtime拒收，不能给Runtime增加Longhorn Volume写权限来绕过此步骤。已有卷不随class变化自动搬目标。
4. W2准备两个**新**OIDC member测试身份的登记/配额/Home步骤。真实UUID/UID/GID/短用户名以实际创建和可信登记为准；输入未到就停止，不使用示例身份。A/B先用不同小容量1Gi/2Gi；GPU0、scratch0，不改旧两用户100Gi额度。 A总预算2000m/4GiB/2workspace，B1000m/2GiB/1workspace；每workspace按1000m/2Gi测试，不能把A总内存设成2Gi。不把测试member提为Coder owner/Lab管理员。
5. W3准备新用户真实CPU工作区联合步骤：NamespaceReady→Home PVC→受控非root初始化→实际READY→现有CPU模板→本人跨节点双workspace共享→另一用户拒绝→停止/重建保文件及正常释放。旧用户仍受管理，新owner必须**追加**到Runtime/准入白名单，不能覆盖旧selector或扩大到全群。
6. 手动/自动备份结果必须来自正确卷、目标和真实Completed状态；失败或开始不能刷新上次成功时间。平台备份与公共数据迁移本轮不另加开发任务。

## 分工和操作边界

原W1/W2/W3现在并行；W1先交NAS target/class小handoff，W2先交身份/API执行输入，W3用这两份最终接线。原W5等三方准确ref/材料齐后增量验；W4暂停，无需新worker。各worker只改所属目录、新的小操作器和报告，不整库覆盖中央或相互目录。

worker不sudo/SSH/真实集群读写/Secret/真实账号库/用户数据，不安装或实际挂载NAS。默认只读的操作材料可交统筹；真实新账号、试验卷/备份、SC重建、目标启用及网络策略变更在具体材料准备好后统一现场验收。不因本轮安排推断已授权迁移旧Home或NAS管理配置。

复用缓存；不下载新Longhorn/CUDA或升级驱动。确有缺项只由W1先报告，再按可信镜像源优先、原总5MB/s约束处理。原代理10.0.0.180:7890位于旧网，本轮不猜测新地址或默认使用。

依据：[Longhorn1.13 StorageClass参数](https://longhorn.io/docs/1.13.0/references/storage-class-parameters/)、[多备份目标](https://longhorn.io/docs/1.13.0/snapshots-and-backups/backup-and-restore/set-backup-target/)。中央只读现场摘要：`target/review-r22-nas/live-readonly-inputs.json`。
