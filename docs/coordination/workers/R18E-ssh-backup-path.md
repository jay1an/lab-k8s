# R18E：只修 SSH 备份路径语义

沿用原 W1、原 W5。W1 先修并自测，完成后 W5 复验；其余暂停，不新开 worker。

输入：中央 `docs/reports/W5-R18B.md` 末尾 R18D；W1 `b30bbc1`；包 `/home/jay1an/coder/target/ssd-maintenance-r18d/two-node-20261123T113403`。

统筹用模拟命令独立复现：远端证据 fresh/host/fs/path/space 五项均 true，计算节点本地不存在 `/data/lab-storage-maintenance`，仍 exit 2、`backup target is absent`。这是远端路径，不应在计算节点创建同名目录。

W1：

1. `local` 分支才查询本地备份目录 exists/st_dev/findmnt/ACL/空间；`ssh` 分支只使用远端证据，不执行这些本地检查，不通过创建无关本地目录绕过。
2. 迁走本地检查时保留远端验证：实际主机、精确路径（等于 `--backup`）、文件系统 UUID、新鲜时间、rw/实际备份身份权限及 ACL、与本次源数据量一致的容量余量。缺失、未知或不符必须阻断；不能只凭路径以 `/` 开头或操作者自填 host 就认为核验通过。probe 应记录实际 hostname/身份，无 force 放行。
3. 计划写清每条命令在哪台机器执行、备份使用什么身份；源端和目标端执行身份必须能保留属主、权限、ACL/xattr 等元数据。实际备份完成且验证之前不能卸载源盘。两节点计划同步更新，不改已通过的挂载恢复/离线演练流程。
4. 构包前直接测完整入口：远端证据齐全且计算节点本地目录不存在→通过；本地同名目录在 `/data`→不影响合法 SSH 模式；证据错路径/主机、过期、权限未知或不足、只读、空间不足→拒绝；local 同盘拒绝保持。仅用临时文件与模拟命令。

交新包及 `docs/reports/W1-R18E.md`，附可复现命令。W5随后只验本缺陷与上述相关拒绝，写**独立** `docs/reports/W5-R18E.md`；不再追加旧 R18B 报告，不重跑旧业务/SHA 矩阵。

区分“维护包逻辑通过”和“现场就绪”：真实 kernel quota 未启用、exportfs/helper 缺失是后续维护输入，不伪造为 Ready，也不要求本轮凭空变成已安装。未授权 sudo/SSH/kubectl、备份写入、停服务、卸载/改盘、安装或部署，不执行旧维护命令。
