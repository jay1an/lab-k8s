# R18B：双节点配额维护包

**现在只给原W1；包完成后再给原W5验。** W2/W3/W4暂停，不新worker。

两节点sudo只读证据已齐：`docs/coordination/evidence/R17/compute-readonly-20261123.json`。均/data=/dev/sdb1/ext4且允许UUID正确，均无project/quota features、无exportfs、helper/enforcement未知；02已恢复可达。不要再要相同盘点，也不要继承旧02不可达阻塞。

## 原 W1

把a665fc4的node01计划收口为两节点分别执行的维护包，保留不同UUID与主机绑定。旧方案仅列tune2fs/remount，不能直接交用户运行。

- 默认只读检查/data占用者、子挂载和实际主机/设备/UUID；未知则阻断写入。不得在control用compute证据检查或改错盘。
- 明确停写、验证备份、离线文件系统检查/启用project quota、恢复挂载、内核accounting+enforcement读回及失败处理。不要假定已挂载文件系统可直接在线启用，先核对工具/内核支持并在临时镜像验证流程。
- 备份候选为control `/data` 的独立维护目录，control当前可用813288325120B、UUID885c6f80-ad07-4926-a066-46a997e380d8；这是候选事实，不是写入/额度批准。先核真实备份数据量/权限/空间与验证方式，不能备份到将改动的同一文件系统，不能覆盖Home或旧文件。
- 按节点逐个维护，不默认全群drain/重启；列必须停止的实际占用者，未明确则不执行。保护系统盘和已有文件，不格式化/分区/递归chown。持久化挂载如需fstab，只提出具体单行差异和回退，留批准，不自动写。
- 列NFS/exportfs、quota-helper最小依赖；优先复用已接受的缓存helper产物，不因PATH无cc就重新下载工具链。未知不能Ready，不用安装服务替代硬配额实测。
- 输出准确默认只读、显式批准后才可写的分阶段工具/命令与保数据回退；列未解决输入。只用自有临时镜像/模拟测试关键拒绝与失败路径，不重跑旧业务/SHA矩阵。

交 `docs/reports/W1-R18B.md` 与包绝对路径。不得现场root/SSH/kubectl/真实data/挂载变更/停服务/下载安装/部署/自动消息。

## 原 W5（等包后）

核验主机/UUID/备份/停写前置、离线流程、失败不冒进、恢复挂载与内核读回，以及默认只读/保数据。用实际临时镜像或明确模拟，不操作真实盘；交 `docs/reports/W5-R18B.md`。通过后统筹再向用户提出具体维护窗口与sudo步骤。
