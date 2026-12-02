# 原 W3 R34G：只补真实卷交接与中止顺序

沿用原会话/分支，接0f6e6e8/92cfc08。实际W2 ea9d922/6d1b8a1的原四项已过，真实CLI→adapter也通过；这些关闭，不再写“等W2 R34F”。读中央 `docs/reports/COORDINATOR-R34F-REVIEW.md`。

继续原包，仅补三个执行缺口：

1. **先验证/恢复旧PVC绑定，后调用W2 abort解除门控。** 当前代码顺序相反。中央用真实W2 CLI+错误PV响应复现：operator报“writes remain blocked”，迁移却已CANCELLED。核对失败须保留原状态和门控，不能先改库再报错。W2在修中止任务/租约，最终同步其小提交。
2. **提供真实后端卷创建与canonical交接。** render只有预绑定PV/PVC，引用的新Longhorn Volume现场不存在，包也没有创建它。静态PV的volumeHandle必须是已有后端卷，见[官方说明](https://longhorn.io/docs/1.13.0/nodes-and-volumes/volumes/create-volumes/)及[示例](https://longhorn.io/docs/1.13.0/references/examples/)。优先采用标准动态RWX PVC，Bound后记录真实PV/handle，再Retain交接canonical；也可明确创建Longhorn卷再静态绑定。不能自造volumeHandle就算完成。处理Runtime会回写Quota的竞争；可用隔离迁移namespace避免临时配额与Runtime对写，不关闭准入或暂停全平台。
3. **复制证据必须约束switch/续接。** 当前目标目录不存在仍可凭旧complete checkpoint返回ALREADY_COMPLETE，switch只检查COPYING。关联正确源/目标卷/PVC UID、实际读回与canonical绑定证据；目标缺失、挂错盘、读回失败、未完成复制都要拒绝switch。保文件/源盘，不强制全盘SHA。中断后按真实阶段续接，不能靠一行complete=true跳过数据。

交可执行阶段命令和必要K8s对象/观察输入，别停在README。只测试这三条及必要相邻路径：错PVC不得先调用abort、后端真实存在/动态创建的流程、复制失败/目标缺失拒绝切换、成功Retain交接可重复验证。自有fixture/mock可验证操作顺序；真实文件/卷/CSI仍联合现场，准确标记边界。

已接受的7白名单/主机只读收集/adapter不重写。统筹另提供源Home只读元数据，未到前继续独立包工作。GPU已单独转W5，无GPU返工。无root/kubectl（含只读）/真实库/用户文件/Secret/NAS/部署/下载，不新worker/自动消息/SHA矩阵。报告 `docs/reports/W3-R34G.md`，本地提交不push。
