# 原W1：保留已过绑定保护，只补真实UID下的中途恢复

继续原c21339b后的worktree/分支，不新开worker。上轮51项中央已过，Retain/volumeName/server保护通过，不撤销或放宽。

补测真实Kubernetes绑定形状后仍失败：PVC.metadata.uid与PV.claimRef.uid最初相等；维护删除PVC成功，在删除PV之前中断；原任务重试时PVC不存在，保留的Retain PV仍有旧claimRef.uid。`_resize_binding` 把“缺claim所以无法现场取得UID”与外来UID混同，抛Conflict，合法任务不能恢复。

中央新功能回归 `/home/jay1an/coder/development/services/lab-storage/tests/test_coordinator_r14_recovery.py:test_resume_after_claim_delete_with_realistic_bound_uids` 已复现。可只同步这个QA函数，原6项保留。测试没有root/live I/O。

请在删除PVC之前持久保存已经完整核验的绑定实例UID及必要维护阶段，恢复时用该已登记证据核对剩余Retain PV的claimRef UID；不能简单在claim缺失时跳过校验。若没有可信的先前证据，或剩余PV uid/来源改变，应继续拒绝。有效中断可续跑，错卷保持不删，文件/身份保持。

不重写其余状态机、RBAC/安装器，不现场写；目标新回归和现有存储模块检查即可，不旧认证/整包SHA。交短 `docs/reports/W1-R14H.md` 与独立提交。统筹在同时推进已通过的Policy/Portal上线；真实存储执行仍等本恢复修订。
