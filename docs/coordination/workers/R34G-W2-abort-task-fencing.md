# 原 W2 R34G：只修迁移中止任务

沿用原会话/分支，接ea9d922/6d1b8a1。原四项中央复测4/4已过，不重做它们/GPU/整套迁移系统。

读中央 `docs/reports/COORDINATOR-R34F-REVIEW.md`。`python3 scripts/review/r34-migration-review.py --abort-boundaries` 使用真实CLI/自有PG新增复现：switch→abort后本次任务仍PENDING（1条），再次begin报open storage task。请在中止事务中正确撤销**本次迁移任务及租约**，保留任务/审计历史，迟到init/READY/FAILED报告不能覆盖已恢复的旧Home；正常重新begin可成功。不要取消其它owner或无关历史任务。

W3在修“先核对/恢复实际旧PVC，再调用abort解除门控”的顺序；你的CLI契约要明确这个前置条件，不能仅DB改回READY就宣称物理回退成功。必要的状态输入/命令小变动先交契约给W3，不扩新前端/新服务。

复用中央可选QA，原4suite保持，新增pending/leased中止、迟到报告拒绝、重试begin通过；若W3尚未修wrong-PVC顺序单独列对方待接，不为全绿放宽判据。真实迁移/部署仍统筹负责。无root/kubectl/真实库/用户文件/Secret/NAS/镜像构建/下载，不新worker/自动消息/SHA矩阵。报告 `docs/reports/W2-R34G.md`，本地提交不push。
