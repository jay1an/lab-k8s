# 原 W1 R34M：主机收尾包，仅准备与隔离测试

沿用原W1，不新worker/分支，不root、不写现网。中央验收基线ea84507，先读中央当前AGENTS/STATUS及COORDINATOR-R34L-LIVE；旧长历史无需重读，不合并中央整树。只新增本任务独立host工具/测试/报告，复用既有代码，不重建镜像/下载/全SHA。

## 已完成事实

r8-admin（913005cc-de2e-4ecc-a987-8dd770bcaf98）已迁Longhorn RWX 100GiB、10000:10000、正常init/READY及真实NAS快照备份Completed。
PV/Policy卷名lab-home-913005ccde2e4ecca9878dd770bcaf98-r34；实际CSI/Longhorn名lab-home-913005ccde2e4ecca9878d-ea93c76f；备份/位置必须沿PVC→PV→handle，不能假定两名相等。副本lab-t4-01/data/longhorn，初始化在t4-02通过。
NAS192.168.1.201:/nas（v4.1）；控制192.168.1.205，/data ext4 UUID885c6f80-ad07-4926-a066-46a997e380d8。计算.210/.211的/data/longhorn/系统盘不可修改。

## 交付

在deploy/candidate-artifacts/legacy-nas-r34/host/新增标准库工具，默认只检查/计划，真实执行需明确--execute且检查host/角色/目录。普通用户临时目录做必要正反例，无真实sudo/mount/systemctl写。

1. **observer映射**：对root保护的/etc/lab-storage-observer/registry-longhorn.json原子合并管理员binding（namespace= coder-u-上述完整UUID、claim=home-UUID去横线、volume=上述PV名），保留其他所有用户字段；从旧NFS observer registry仅移除这个已迁管理员。NFS实际路径从对应unit的LoadCredential=registry读取，不猜路径、不打印policy-token。保留mode/owner，短重启对应专用observer。Longhorn位置已有统筹一次性真实采样，需此次补持续采集。
2. **旧备份归档**：固定源/data/lab-longhorn-backup（上次21文件、42目录、243098B，root属主，另有隐藏项），复制到NAS平台备份独立子目录，例如platform-backup/legacy-control-r34/，不混入nas-main现有备份结构。NAS root-squash目标99:99，不要求chown成0；复制内容并保存源元数据清单，所有小文件直接读回比较，无SHA。拒绝symlink越界/来源变更/未知非空目标，失败保留源；只卸载自己创建的临时挂载。
3. **最终退役阶段**：当前尚不能执行。需统筹提供实际RETIRE-READY输入，证明旧成员/试验清退、预留释放、无旧NFS PVC/PV/运行消费者、无旧default目标依赖、管理员READY/NAS备份、归档读回通过。缺少任一项就拒绝，不能依靠合成true或清单名称宣称可退役。
   控制只处理精确旧源/专用exports片段与lab-nas-legacy-address.service、已不用的lab-storage-executor.service/lab-storage-runner.service/lab-storage-observer-nfs.service；compute只处理lab-nas-legacy-route.service。不得批量停lab-storage-*、不得停Longhorn observer或lab-storage-internal-tunnel.service（可能共享），不改全局NFS客户端/iSCSI/multipath/系统盘。未清点的目录/导出保留，不能rm整个/data/lab-storage-platform或/data。
   数据删除只允许用户已批准的旧r8-member目录和已验收迁移后重新核为空的旧r8-admin目录；r22a/r22b/真实NAS数据一律保护。具体路径来自统筹真实白名单，不从任意用户输入拼接或猜旧试验路径。

给阶段化OPERATOR说明与可复用root包入口。阶段observe/archive可先准备；最终retire依赖W2账号收尾和统筹集群清退。W1/W2可以同时开始；W5等两者提交后短验，真实root由用户终端执行。

交docs/reports/W1-R34M.md、具体ref、少量有意义测试和未执行项。本地提交不push，不自动联系其他会话，不扩展到NAS镜像仓库或新存储架构。
