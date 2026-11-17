# 原W1：仅修resize幂等/恢复/归属及实际维护权限

沿用原分支，合入 `coordination-round14-review-v1`，读 `docs/reports/COORDINATOR-R14.md`。原45项已过，不重写安装器/runner。保留中央 `test_coordinator_r14_recovery.py` 的功能断言并修到通过。

- 已完成resize重放必须先按owner+原请求校验并返回已保存结果，不能因user.quota已更新就previous不等而拒绝，也不能重做破坏操作。后续又有新调整时，旧任务重放不得倒退当前实际状态。
- 维护删PVC/PV后重建失败，当前重试被“旧claim不存在”挡在恢复逻辑前。按已保存阶段及**实际回读**恢复缺失对象，验证同一身份/文件，支持同attempt重领以及W2失败后新任务代次的安全重试；不要只把NotFound吞掉就报READY，也不能盲信stage跳过quota核实。
- 所有删除前核对完整Namespace/PVC/PV的owner/manager/claim UID关系/CSI server+share+volumeHandle等可信绑定；同名Retain不代表可删。发现外来owner/源改变，在配额修改/删除前拒绝。正确更新当前task/resize状态，不能从旧首次任务返回假READY。
- 修candidate维护RBAC：不能在lab-candidate-r8数据库Namespace授予PVC维护。交两用户Namespace的Role+Binding、候选SA引用、必要集群Namespace只读/PV权限；delete/update按已知试点对象名收窄，不发通配/管理员kubeconfig。namespace get不能靠namespaced Role授权。与W3 A包组成真正可用接线。

只补这四项，新增必要故障恢复和绑定负例，跑目标测试/包内入口；原已过功能不重做整包SHA/旧认证矩阵。真实硬配额/NFS/集群删除重绑仍留联合，worker无sudo/live队列/真实库或/data写。交短 `docs/reports/W1-R14F.md`。
