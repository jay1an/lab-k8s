# SSD个人数据盘：讨论方案，未部署

2026-11-19。用户提出：利用所有计算节点/data SSD，为每个用户提供固定容量个人磁盘，Home仍NAS挂载；SSD盘定期同步NAS，考虑替代/scratch；盘在A而Pod在B仍希望可访问。此文件是方案评估，不代表已选定存储产品、批准安装或迁移已有数据。

W5当前仍在运行，旧R15S不结案；W1/W2新R15S报告已找到，尚未独立验收。不要中断W5、重派已完成W3/W4，或用讨论覆盖原CPU/GPU修复任务。

## 已知现场边界

- 历史CURRENT-STATE/存储盘点（11月13日）记录lab-t4-01数据盘约1.72TiB，lab-t4-02约915.8GiB；不是本轮实时空闲或性能证据。
- 旧scratch能力记录：01的/data为ext4，project quota未启用；02实际设备/配额未核验。SSD后端、当前空闲、现有数据、网速/时延和CSI运行条件需重新只读盘点。
- 现有Home两测试身份已完成NAS式NFS/100GiB服务端限制，路径和账号UUID绑定保留。真实NAS不需要加入Kubernetes。
- 当前Scratch关闭；本讨论不自动删除字段/API或启用新SSD卷。

## 建议用户可见布局

| 路径示例 | 角色 | 生命周期 |
| --- | --- | --- |
| /home/<user> | 配置、轻量代码等，保持NAS Home | stop/delete workspace仍保留 |
| /work | 固定容量SSD个人持久盘：环境、依赖、编译、小文件工作集 | 按不可变用户UUID绑定；stop/delete workspace不自动回收 |
| /datasets、/models或单独NAS数据目录 | 大文件、公共只读数据、归档/结果 | 沿用权限；个人可写大数据另单独登记，不把公共卷改可写 |

这里/work是示例命名，不硬编码或直接创建。SSD额度与Home额度分开，不能把原Home100GiB当作已经批准的SSD100GiB。个人盘可按容量/扩容策略治理，不一定需要制作raw/qcow2文件；可用CSI块卷或硬配额目录。

首版按路径决定数据放置。普通个人卷不会自动按文件大小在NAS/SSD间搬运；虚拟环境/工具缓存若继续放Home仍会走NAS，需在镜像/环境配置中明确放到/work。

## A盘、B Pod：可选路线

| 路线 | 跨节点 | 性能与成本 |
| --- | --- | --- |
| 本地持久SSD卷 | 原生local PV绑定A；调度跟随卷，换节点要受控迁移 | 最直接的本地IO；A坏则等修复或从NAS恢复，GPU型号也必须与A匹配 |
| SSD目录经NFS导出 | B可经网络访问A | 比较直接；远端访问有网络延迟/吞吐限制，A是故障点，不能宣称自动本地缓存 |
| 网络块/分布式存储，如Longhorn候选 | 同一逻辑卷可挂到不同节点，按挂载/副本协议切换 | 可做副本、NAS备份；增加CPU/内存/网络/存储运维开销。跨节点写和复制不等于本地SSD性能 |

如果“无论GPU在哪个节点，都能使用同一盘”是硬需求，应优先评估第三条；若本地IO优先且接受卷绑定调度，第一条更简单。两者都需要先验证，不直接推荐安装某版本。

Longhorn官方说明best-effort数据本地性会尽量在Pod节点保留副本，但不保证；最佳实践推荐SSD和10Gbps节点网络，硬件建议为3节点。本集群虽有3个Kubernetes节点，拟参与SSD副本的计算节点只有2个，需要独立验证容错；允许控制节点参与控制组件不等于把其磁盘计作第三个SSD副本节点。

两副本100GiB个人盘，至少需要约200GiB副本数据空间，另有快照/备份/安全预留；只有两存储节点且每份副本必须异节点时，逻辑容量受较小节点限制，不是简单把两盘容量相加。A/B任一损坏后，剩余单副本的降级和重建策略需验证。

## 挂载与并发

“Pod从A停止后在B重启挂同一盘”和“A/B两个工作区同时挂同一盘”是不同需求。首种适合单写者网络块卷，需确认旧节点卸载/隔离后才能切换，网络分区不能双写。第二种需要RWX共享文件系统，不能把普通ext4块设备同时挂到两台机器。

Longhorn通用RWX通过share-manager NFSv4服务器提供多节点文件共享；它支持共享访问，但不是每个客户端都享有本地副本IO速度。当前等待用户说明是否需要同用户多工作区跨节点并发写，不默认将其现有多工作区能力取消。

## 与NAS同步的语义

- SSD作为主工作盘时，定时同步NAS是备份/恢复策略，并不自动使它变成可丢弃缓存。备份任务要有成功时间、待传量、失败告警、保留版本及恢复验证。
- 例如每15分钟备份不等于最多只丢15分钟：还取决于备份成功和传输进度。未完成备份的节点故障数据可能无法恢复。
- 对在线数据做应用checkpoint或一致性快照后备份，不直接复制正在写的磁盘镜像。NAS备份目录与用户直接写的大文件目录分开；不将两边都可写再双向rsync作为一致性方案。
- Longhorn可将备份放外部NFSv4目标，NAS无须成为集群节点；该备份存储由Longhorn管理，不等同于NAS里直接可浏览/编辑的原文件树。
- 若实际目标是“NAS持有权威数据，任意节点SSD自动缓存热点、可随时丢弃重建”，需缓存文件系统/数据管理层另评估。JuiceFS等具有这种读缓存能力，但引入元数据/对象存储体系；其异步写缓存存在上传前故障丢数据/其他客户端不可立即读的边界，不作为简单定时同步的等价替换。

## 若继续实施的顺序

1. 只读盘点两节点/data实际设备、文件系统、剩余量/现有目录、网速与时延；不做格式化或接管整盘。
2. 确认个人盘是否跨节点并发写、SSD额度、备份可接受数据损失窗口；按此前讨论使用单写者或共享文件系统，未答前保留两条设计。
3. 独立测试卷验证容量越限、A→B切换、保文件、越权/跨用户拒绝、备份/恢复、节点故障；同时测GPU负载下IO和网络影响。
4. 再接Policy额度/卷状态、Runtime调度/挂载与模板、门户SSD用量/备份状态。stop/delete只释放计算资源，SSD个人盘保留；显式删除盘是另一个受控动作。
5. 如果采用SSD持久个人盘，发布兼容迁移后再退役旧Scratch UI/字段，不在本轮讨论阶段破坏现有API。

## 官方依据

- [Kubernetes PV节点约束](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#node-affinity)、[等待消费者后绑定](https://kubernetes.io/docs/concepts/storage/storage-classes/#volume-binding-mode)。
- [Longhorn数据本地性](https://longhorn.io/docs/latest/high-availability/data-locality/)、[资源/网络建议](https://longhorn.io/docs/latest/best-practices/)、[RWX](https://longhorn.io/docs/latest/nodes-and-volumes/volumes/rwx-volumes/)、[NFS备份目标](https://longhorn.io/docs/latest/snapshots-and-backups/backup-and-restore/set-backup-target/)。
- [JuiceFS社区版读写缓存](https://juicefs.com/docs/community/guide/cache/)。引用的是功能原理，未指定上线版本、安装包或下载任务。
