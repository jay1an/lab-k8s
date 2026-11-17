# 原W1：只补维护删除前的完整绑定保护

继续你现有21db023后的原树/分支，不新增worker；不必等新的中央tag。上轮重放、缺claim恢复、外来owner三项均已通过，原48项通过，不重做它们。

中央刚复现三个仍会成功执行resize的错误输入（新回归在 `/home/jay1an/coder/development/services/lab-storage/tests/test_coordinator_r14_recovery.py`，你可以只同步该QA文件）：

- 同名PV被改成 `persistentVolumeReclaimPolicy=Delete`，未拒绝即删除/重建；真实CSI情况下这可能危及底层文件。
- PVC.spec.volumeName 指向 another-volume，仍未拒绝维护。
- PV.csi.volumeAttributes.server 改成外来地址而volumeHandle保留原值，仍未拒绝；share/handle缺失也不能因为if非空才校验而跳过可信源验证。

只修 `_resize_binding` 的完整检查，在任何改quota/删对象之前核对 Retain、PVC volumeName、claimRef及有值时的UID绑定、CSI driver/server/share/完整volumeHandle，预期来自已保存可信配置/UUID。必需字段缺失拒绝，错误对象保持原样；不要只补这三个值而留下同义绕过。合法的中途缺PVC/PV仍按已记录维护阶段恢复，不因加强检查破坏已过恢复。

不重写状态机/RBAC/安装器，不sudo/真实盘/集群/队列写，不读live私密。跑中央6项（原3+新增3）及必要原回归，保留功能断言；交短 `docs/reports/W1-R14G.md` 和单独提交。W2/W3已通过，统筹同时准备控制服务部署包；本补修只阻止启用真实存储resize，不重跑认证/整包SHA。
