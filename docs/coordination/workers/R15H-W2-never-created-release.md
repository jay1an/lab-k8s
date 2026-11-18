# 原 W2：优先补“构建失败且从未创建 Pod”的安全退账

复用原分支/工作树，合中央 `coordination-round15g-template-import-accepted-v1`。R15G 环境/型号和并发幂等任务继续；这里是首次真实 CPU 创建发现的生命周期缺口，**先交最小可执行契约给统筹/W3，再补后端，不用等 GPU 模块全部完成**。可与W3调度小修同步启动，不新增worker。

## 现场事实（不要读取真实库或private）

- 官方候选 CPU 模板已真实导入成功，成员build `45cc4280-094a-4083-b232-6a6c289f173d` 已被helper/Policy批准，创建预留 `286ccd62-9395-453d-99bc-34bf0a69f6b7`（2CPU/4GiB/1workspace）及binding。
- 因模板 affinity 与现有Go规则不兼容，Deployment被拒，未生成任何Pod/UID。工作区 `0c89798c-8e90-4932-9f8a-4203ec5a7ab3` 后来经官方成员API stop succeeded、delete succeeded，GET410，Service/Deployment/ReplicaSet/Pod均无残留。
- RESERVED 的 expires_at=2026-11-18T12:07:35Z，超过后仍保留。原因不是后台服务未运行：`ExpireReservations` 只选择已有Pod missing/failed observation的实例，Runtime.observe在prev.UID为空时直接跳过。不能把代码里遗留的10分钟字段当作释放已实现。
- 当前used=0，reserved=2000m/4GiB/1workspace；统筹未SQL清零、未造Pod UID或虚假observation。脱敏证据 `/home/jay1an/coder/development/target/prepare-cpu-r15g/evidence/no-pod-reservation-held.json`。

## 交付边界

1. 新增明确的“从未创建对象的失败实例”可信释放路径，保留现有Pod UID观察/活Pod保护。不能单靠超时、用户说stop、HTTP404或一次空LIST释放；不能给missing observation虚构UID来复用旧接口。
2. 以真实服务身份核验 owner/workspace/build/reservation/spec_revision/namespace绑定。后端用现有官方Coder只读凭据核实对应构建已终止失败/取消，或可信停止/删除已完成；结合Runtime成功、完整、必要时连续的Pod及可能继续产生Pod的工作负载LIST，排除正在创建/仍有Deployment/ReplicaSet/Job/未知LIST等竞争情形。具体wire先给可执行样例和验收规则，交统筹后供W3接线。
3. 初期只允许 RESERVED 且该reservation从未有可信Pod记录的场景；COMMITTED/曾观察活Pod继续原规则，不能顺便放宽。处理同实例幂等和跨实例重放，旧build证据不能退当前新build额度；凭据/上游读取失败时保留额度而非放行。
4. 释放与ledger扣减/audit同事务，重放/并发只退一次；不改用户budget/Home/Grant，也不把待释放状态包装为0。能恢复现场这条已有 RESERVED 记录，而非只支持以后新记录。
5. 随机独立PG目标测试至少覆盖：真实无Pod失败释放；队列/进行中不退；不完整或失败LIST不退；控制器仍可能产Pod不退；错身份/旧build/replay不退当前；COMMITTED或曾有Pod走原保护；同实例并发恰一次；上游未知保留。保持原账本观察用例，不重做身份矩阵/整包SHA。测试库/服务清理。
6. 写 `docs/reports/W2-R15H.md`，明确W3接线入口、向后兼容及实际测试。只改Policy/增量契约；不要写W3目录、访问真实账号库或执行root/集群/节点导入。统筹合流后统一构建需要更新的服务，避免多个零散终端步骤。
