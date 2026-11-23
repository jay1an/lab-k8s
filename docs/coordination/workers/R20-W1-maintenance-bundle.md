# R20：原 W1 准备具体维护包，再由原 W5 审核

输入：中央 `docs/coordination/evidence/R19/field-observations-20261123.json`；W1 R19 `b8d4256` 与已过的 R18E 工具/主机包。沿用当前工作树，复用已有实现，不重建整套工具或重跑旧矩阵/SHA。

现场已确认：两 compute 的 `/data=/dev/sdb1`、UUID/fstab 均正确，各 `du -sx -B1` 仅 20480 字节；control `/data` 空间 813288386560 字节，备份目录尚不存在。control 既有 Home/NFS/数据库须保留。三台均缺 getfacl；compute 缺 exportfs/quota/repquota。`command -v nfs-server` 失败不代表 systemd 服务不存在，不能据此停改服务。compute 的消费者清单仍未知：原脚本没有保留 fuser 的 rc/stderr。

W1 交付用户可执行的**分阶段维护包**与简短 `docs/reports/W1-R20.md`：

1. 先补最小只读占用诊断：工具存在性、fuser rc/stdout/stderr 与必要的只读交叉检查；区分正常“未发现占用”和执行失败，未知必须停。不让用户重跑三份完整 JSON，也不自动 kill/停工作区。
2. `prepare` 阶段明确主机与最小变更：control 只新增独立备份目录和所需 ACL 工具；compute 补配额/NFS/ACL/占用检查工具及复用现成 quota-helper。先查缓存，缺项列准确包/下载计划；本轮不下载安装。不得升级/移除其它包或改旧 NFS/数据库。实际安装可能启动服务须在计划中说明。
3. `enable-node` 一次只允许一个已登记 compute 的独立 `/data` SSD；先 01 后 02。重新核对身份和占用，明确批准停写清单，停写后最终备份到 control 并验证，随后才允许卸载、检查文件系统、启用 project quota、恢复挂载。备份保 numeric owner/ACL/xattr，给出适用于**交互 SSH/sudo**的真实操作，不使用会卡在远端 sudo 密码的流式管道。任何暂存需交代位置/容量上限/权限；系统盘不得承载个人盘或大体积暂存。
4. 原始 fstab/mount 先留存；若需持久化 `prjquota`，仅给对应 UUID 的 `/data` 一行最小差异，检查其它行不变，写入须包含在之后的批准范围。e2fsck 返回值、备份不完整、占用未知、错盘、恢复挂载失败均有明确停止点。恢复挂载不等于撤销文件系统特性，不自动恢复写入或格式化。
5. `verify` 以 quota-helper 内核 accounting/enforcement 实际读回为准，特性列表或命令 exit 0 不能代替。当前阶段做到配额能力和专用 NFS 工具可用；用户空间登记/导出/PV/PVC/真实跨节点与越限试验留后续 W3 联合接线，不伪造 UUID、预算或 Ready。

包需带 preflight/分阶段准确命令/失败保数据步骤；默认不执行写操作。W1 仅在临时文件与模拟命令验证路径/阶段，交新包路径。不要再交只有示例的长方案。

**顺序：先发 W1 → 新包完成再发原 W5 → 统筹审阅具体变更并与用户确认维护窗口。** W5 只增量审错主机/错盘拒绝、占用未知与备份未完成不卸载、两端元数据与交互流程、fstab 单行及失败停止、quota 读回，写独立 `docs/reports/W5-R20.md`。其余 worker 暂停，不新增 worker。

两 worker 均不 sudo/SSH/kubectl，不操作真实盘、数据、服务、备份目录，不下载/安装或执行旧维护命令。当前用户只提交了只读结果，尚未批准以上写入。
