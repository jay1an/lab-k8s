# 原 W1：只准备节点01的配额维护方案

现场只读结果已到，见 `docs/coordination/evidence/R17/compute-readonly-20261123.json`。node01的/data=/dev/sdb1、ext4、允许UUID正确；features未列project/quota，helper缺失，exportfs不可用，内核enforcement仍unknown。node02从control不可达，不能假定其状态与01相同。

本轮只准备，不执行现场操作：

1. 复用仓库 `scripts/storage/offline-ext4-repair.py` 的经验，生成仅针对node01允许UUID的保数据维护计划；旧脚本可能针对control/Home，不能直接拿旧plan跑compute。列出当前/data占用者/子挂载的必要只读检查、备份位置/容量验证、停止写入和维护窗口、文件系统检查/启用project quota/重新挂载/内核读回步骤及失败处理。未拿到证据前不声称可执行或无停机影响。
2. 绝不格式化/分区/动系统盘、递归接管旧目录；不自动停工作区/服务、卸载data或改fstab。需要这些动作时列明确范围留用户批准。旧数据与Home保留，quota unknown不能Ready。
3. 列出NFS服务/exportfs及quota-helper最小依赖与缓存可用情况，只做准备；不下载/安装、不改导出/网络。真正服务启用仍需受控node/CSI挂载和Pod直RPC隔离验收。
4. 交 `docs/reports/W1-R18.md` 及默认只读检查/维护计划产物，给出准确所需用户命令。不要重复已有普通挂载盘点，不重跑旧业务/认证/SHA矩阵。

参考上游说明：https://man7.org/linux/man-pages/man8/tune2fs.8.html （project、quota、-Q prjquota）。先核对目标工具/内核要求，不把功能启用当成格式化，也不保证尚未验证的在线变更。

仅本机准备与自有临时模拟，无root/SSH/kubectl/真实data读写/Secret/部署/自动消息/新worker。W2/W3/W4/W5暂停；node02由用户先恢复可达，再补其只读结果。
