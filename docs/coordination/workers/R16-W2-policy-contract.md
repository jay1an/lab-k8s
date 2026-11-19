# 原W2：先交SSD契约，再实现额度/任务/同步后端

沿用原worktree/分支，保留R15S fcd7874/30c7fae供当前W5验；旧反馈独立小提交。只改Policy/helper及新增contracts/自己的报告，不重写Home/GPU旧功能。

## 先修旧回归，小提交后继续新契约

中央R15S实际复查：externalIn参数只参与重放比较，没有应用/写入数据库。成功刷新total2/allocated1仍external0/available2；旧同型占用和无Pod预留两个已过正例回归。`scripts/review/fixtures/r15s-external-positive_test.go.txt`（与r15q fixture配套）和中央R15S报告已给证据。在同一类型行锁事务中应用新external、推导available并写回，拒绝时全部不变；externalIn=nil的旧调用语义保留。先独立小提交交W5，再继续SSD，不要带着回归扩功能。仅回归相关5项，不重跑全认证/Home矩阵。

## 第一项：可执行小契约，先交W1/W3/W4

新增独立SSD增量OpenAPI/JSON样例，不重写已冻结portal-public.v1.1。至少定义：
- 个人空间视图：id/owner/status/来源节点显示名、desired/effective容量、used/free（未知用null）、last_error/可重试、revision。Home与SSD额度独立。
- 管理员逐用户配置/开通/扩容；本人读取；owner/namespace/UID/服务器路径由服务端决定，不取客户端自报。无容量不能无限，缩容不删文件，容量承诺按来源节点原子记账，不超卖，不因每个workspace重复扣。
- 本人自动同步设置开/关与允许的频率、手动立即同步、当前任务与上次成功时间；API UTC RFC3339。成功时间只在受控执行结果确认备份发布后更新，失败保留旧值；源快照时刻与完成时刻分开。
- W1内部角色受保护的能力登记/空间claim-report/同步claim-report契约；W3 desired-state、admit/helper/Decision所需已Ready空间/PVC与可信UID信息。保持公共/内部监听和角色隔离，普通用户不能触发任意host路径动作。

小提交附真实HTTP样例和错误形状，让下游无需等整个后端。W1分配POSIX/project身份及执行事实；你只验证保存，不能在各节点另分UID。

## 实现

1. 增量迁移和API完整owner/admin/CSRF/幂等，持久化空间、任务、节点预算与同步设置；默认不伪造READY、used=0或成功时间，NAS未配置明确Unavailable。同步频率由管理员允许集合校验，不接受任意cron/URL/命令。
2. 同空间同步只有一个活动任务，手动/定时/重启幂等；可选调度loop与取消未来调度，普通用户只能自身。进度无真实总量时不编百分比；后台任务失败原因/重试可见，不无限pending。
3. 写desired容量不等于已生效，读回W1报告确认后再Ready/effective；失败保原容量/数据。配置NAS备份独立预算/版本保留边界，不借Home100GiB或把NAS当自动故障副本。
4. 把Ready的SSD个人空间加入可信admit/helper/Decision/desired-state，只白名单本用户PVC与准确UID，支持多个workspace共享。兼容旧CPU模板，不要求未接新模板的现有workspace突然必须有SSD；新挂载特性用受控新版本启用。
5. **Scratch暂时关闭**：拒绝公共申请/可信参数里的正数Scratch，旧字段保0；不删除既有记录/列，不影响Pod必要ephemeral-storage、/tmp，不能把SSD算成Scratch。
6. 目标测试用真实HTTP/随机PG：两用户权限、不同容量承诺并发、同人多workspace不重复扣、手动/定时同任务、成功/失败时间语义、角色伪造和Scratch>0拒绝。新旧迁移兼容，旧CPU/Home/GPU只跑受影响回归。

交 `docs/reports/W2-R16.md`，契约先交、实现后交，不等W1真实宿主安装。无root/SSH/kubectl/真实库/Secret/private/下载/部署，不新增worker或自动消息。
