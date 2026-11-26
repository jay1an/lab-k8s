# R23：用户网页反馈，原 W2/W3/W4 并行

**已实际发布：** 用户镜像导入完成，统筹已更新两服务并激活新模板。
[现场结果](../../reports/COORDINATOR-R23G-LIVE.md)。全部worker无新任务；用户刷新验页面。
运行a1/a2保持，真实磁盘用量需之后择时明确更新并重启一个工作区，不自动启停。
以下待导入/派工均为历史，不重复执行。

**R23G已验收通过并合入，所有worker暂时无新任务。**
[更新包与准确终端步骤](../../reports/COORDINATOR-R23G-READY.md)。两个服务镜像已构建，
新模板已真实导入成功但未激活；等用户控制终端导入count=2后统筹直接发布。
现有a1/a2保持运行，不擅自重启以采集新指标。以下R23/R23F/R23G提示词均已执行，勿重发。

**R23F复核更新：** 原7项已过；W2当前build方法尚未接handler、超时未真正生效及缺值仍变0，
W4还缺关闭池/未知数据状态保护。现在只同时发 `R23G-W2-finish-wiring.md` 与
`R23G-W4-status-guards.md` 给原两人；下面R23F提示词已执行，不重复派。
[具体结果](../../reports/COORDINATOR-R23F-REVIEW.md)。W1/W3/W5无新轮，现网不动。

**2026-11-26验收更新：** W3已接收合入；W2/W4各有实际接线遗漏，暂不发布。
只将 `R23F-W2-real-metadata-build.md` 与 `R23F-W4-visible-flow.md` **同时发给原W2/W4**。
W2先交DTO小ref供W4最终接线；W3/W1/W5暂时无新任务。下方三人R23初始派工已执行，
不要重复发送。[本轮验收](../../reports/COORDINATOR-R23-REVIEW.md)。

无需新开worker。三份提示词现在可**同时发送**：

- W2：`R23-W2-workspace-disk-dto.md`，工作区规格/过期标识与个人盘只读数据，先交DTO小提交。
- W3：`R23-W3-disk-usage-metadata.md`，模板固定statvfs采集及真实新源码模板包。
- W4：`R23-W4-portal-disk-feedback.md`，申请语义、工作区规格、单一个人盘卡与整盘备份。

共用中央 `contracts/R23-PORTAL-PERSONAL-DISK.md`，不互等开工：W2按固定metadata契约可先实现；W4兼容旧API先做UI，W2小ref后接真实DTO；W3模板包准备后统筹导入并采集。最后统筹组合验收、准备准确发布步骤，无新W5整轮/旧全矩阵/SHA框架。W1/W5暂不用派活。

worker不得操作现网。用户已正在使用a1/a2；统筹根据用户“请继续工作”回复已完成a2单独更新、connected，a1原构建/Pod与共享盘保留。不得执行旧试验的全工作区stop清理入口。
