# R23：用户网页反馈，原 W2/W3/W4 并行

无需新开worker。三份提示词现在可**同时发送**：

- W2：`R23-W2-workspace-disk-dto.md`，工作区规格/过期标识与个人盘只读数据，先交DTO小提交。
- W3：`R23-W3-disk-usage-metadata.md`，模板固定statvfs采集及真实新源码模板包。
- W4：`R23-W4-portal-disk-feedback.md`，申请语义、工作区规格、单一个人盘卡与整盘备份。

共用中央 `contracts/R23-PORTAL-PERSONAL-DISK.md`，不互等开工：W2按固定metadata契约可先实现；W4兼容旧API先做UI，W2小ref后接真实DTO；W3模板包准备后统筹导入并采集。最后统筹组合验收、准备准确发布步骤，无新W5整轮/旧全矩阵/SHA框架。W1/W5暂不用派活。

worker不得操作现网。用户已正在使用a1/a2；统筹根据用户“请继续工作”回复已完成a2单独更新、connected，a1原构建/Pod与共享盘保留。不得执行旧试验的全工作区stop清理入口。
