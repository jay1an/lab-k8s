# 当前管理员空盘试点

仅适用于r8-admin（913005cc-de2e-4ecc-a987-8dd770bcaf98）。用户终端已确认旧目录为空，UID/GID10000、0700；保持100GiB和管理员角色。原始元数据见`docs/coordination/evidence/R34/control-host-metadata-20261202.json`。

这次不运行通用非空目录复制、不创建过渡PVC、不把Quota临时改成200GiB。目录若在实际门控窗口重新检查时不为空，停止此方案并保留原盘。其它用户盘不动。

## 已执行的清单

- `longhorn-volume.yaml`：新100GiB、V1、单副本RWX，显式备份目标nas-main；仅现有两compute的`/data/longhorn`磁盘具备Longhorn调度资格。
- `canonical-pv.yaml`：Retain，绑定同一后端卷，预留给管理员canonical claim。
- `canonical-pvc.yaml`：保持原claim名称，补齐Runtime所需owner/backend标签，100GiB；**不能在旧NFS PVC仍存在时原地改driver/class**。
- `target.json`：实际迁移CLI输入；`PLAN.json`记录空盘限制和前置条件。

2026-12-02 已在COPYING窗口完成源空盘检查、受控替换canonical PVC，真实Runtime init/READY及NAS整卷备份通过。此目录现在是已执行记录，不能整目录重放。旧NFS PV/目录仍保留待退役。

## 联合执行顺序（1–6已执行，7待收尾）

1. 部署含迁移门控的新Policy/schema27，验证正常登录和当前角色。旧Policy不能保护迁移窗口。
2. 通过已有受保护storage接口登记Home identity：owner UUID、uid/gid10000、linux_username=r8-admin。实际只读查询确认当前此身份行缺失，必须先登记，不能等初始化失败再补。
3. 确认管理员无活动工作区/预留/存储任务。W2 begin后，再由受保护终端核实旧目录仍为空且UID/GID一致。保留管理员登录和其它账号权限。
4. 分阶段创建新Volume/PV；保留旧NFS PV和源目录，受控删除旧canonical claim后创建同名Longhorn PVC，核实新claim UID、PV/Volume关系。每一时刻管理员最多占一个canonical PVC，不与Runtime配额循环对写。
5. 使用匹配的target调用switch，让Runtime真实领取任务、初始化并上报READY；检查100GiB、UID/GID、真实写入和nas-main。新卷状态不能由脚本直接写成READY。
6. 验证管理员仍可登录管理，r22a/r22b盘/额度/实例保持。失败时保留两盘和门控；需要中止时先恢复并核对实际旧绑定，再W2 abort，不仅改数据库。
7. 管理员新盘通过后，旧237KiB备份树移到NAS独立归档目录，小量文件实际读回；旧成员/7试验白名单依次退役，最后才停旧地址兼容服务。当前清单不执行这些删除。

通用`operator.py copy/verify`的非空数据迁移能力不在本次生产验收范围；不能用本试点结果批准任意非空用户迁移。真正的主机/集群执行包由统筹在本候选验收后准备，当前只提供有限试点输入。

## 实际卷标识

Kubernetes PV名/Policy Home.volume仍为`lab-home-913005ccde2e4ecca9878dd770bcaf98-r34`；底层Longhorn卷及PV.csi.volumeHandle为`lab-home-913005ccde2e4ecca9878d-ea93c76f`。
两个名称是独立字段，备份和位置观测按PVC→PV→CSI handle解析。Longhorn1.13会自动修正超过40字符的卷名；原长名字被服务端缩短，首次绑定因此无法挂载。
现已保留实际空卷、只重建尚未初始化的绑定，补回正确handle，正常Runtime写入/READY及NAS备份均通过，没有改写Policy READY或迁移目标。
后续创建前验证后端名<=40且读取admission结果；名称变化时必须在删除旧claim之前停止。实际root检查和完成证据见docs/coordination/evidence/R34。
