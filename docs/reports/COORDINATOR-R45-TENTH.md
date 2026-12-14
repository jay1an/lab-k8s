# R45 第十次复审

2026-12-14，新加坡时间。W3 解析包已合入 **cc498340**。W2 的 **c52e7d8a** 是契约草案，暂不冻结为线上接口。下轮分别转发 W2、W3，可并行。未操作现场，门户 80940562 的发布准备独立进行。

## 统筹验收与接口决定

- W3 256c4136 的 homebackup 包在中央连续运行 50 次通过。固定版 check.sh results 和 home 通过。早期同刻冲突、同一 UID 已被更新的冲突、无关手动记录都不再遮蔽明确的最新成功。冲突发生在最新时刻、缺少可靠顺序时仍保留 unknown。当前只是解析包，未注册定时采集或写入 Policy。
- W2 的四项样例测试通过。用同一 owner、PVC、卷和任务的 failed.json 与 success.json 回放。两条分别解析符合各自状态。合在同一次扫描中，失败记录缺少完成时间，W3 两种输入顺序均返回 unknown / ambiguous_run_order。补入较早且可信的完成时间后得到 success。W2 的 test_latest_run_selection 按 observed_at 和 run_id 选 success。两种算法适用的层次不同，不能将扫描到的每个对象分别发给 Policy 重新选最新运行。
- 统一为**当前绑定的定时备份状态快照**。Runtime 对同次扫描的全部相关记录做一次 Evaluate。Policy 根据快照观察时间防止旧快照覆盖新快照。相同时间的矛盾快照拒绝并保留原记录，不用 ID 字典序推断胜者。无可靠结果时允许明确报告 unknown，不伪造运行 ID 或成功时间。
- Policy 端 homes.volume_name 对应 Home 初始化上报的 PV 名，见 services/lab-runtime/internal/controller/home_task.go 的 report.Volume。Longhorn 卷 CR 名和 PV 名可能不同。homes.init_pvc_uid 在 home_init.go 写入，storage_tasks.go 也已有比对。它是初始化记录，并非实时 K8s 查询。缺失、变更或不匹配时须阻止误归属。
- 在中央执行 `scripts/review/r45/check.sh replay cc498340 c52e7d8a` 可复跑。该探针分别运行 Python 契约测试和 Go 合成记录回放，不是 HTTP、数据库或物理卷验收。

## 转发 W2 · 定时备份快照接收与本人查询

沿用 /home/jay1an/coder/worktrees/w2-round6-auth-evidence 的 c52e7d8a，对照中央 /home/jay1an/coder/development 的 cc498340 及 docs/reports/COORDINATOR-R45-TENTH.md。W3 同步做纯映射，不必等其提交。请按以下约定修订 contracts/r45 并实现隔离可测的 Policy 接收与查询，独立提交契约与实现。手动 claim/report、active、latest、顶层 last_success_at 均保持现有含义。

1. 继续使用 `POST /internal/v1/storage/home/backups/observations`，限 storage 服务角色。每个请求是一次扫描的判定结果。沿用草案字段，但 run_id 可空，无实际运行标识不得编造。可确认的运行用 `scheduled:<job_name>:<backup_uid>`，job_name 为 lab-home- 加去连字符的 owner UUID。volume 传当前 PV 名。无新数据仅限明确证据，backup_uid、backup_name 和 completed_at 为空。unknown 允许没有运行标识，禁止推进成功时间。reason_code 仅限双方约定的稳定枚举，禁止接受或回显原始错误。统一约定 success、failed、no_new_data、unknown 的公开原因分别为 longhorn_backup_completed、longhorn_backup_failed、longhorn_reports_no_new_data、unknown。内部诊断不进入成员响应。
2. 核对 READY Home 的 owner、volume_name 和 init_pvc_uid。可参考 internal/store/home_init.go 和 storage_tasks.go。换盘后隔离旧结果，缺少初始化证据不能猜测归属。observed_at 为本轮扫描时间，用解析后的绝对时间判断新旧。相同快照重试幂等，旧快照或同刻相矛盾内容返回 409。成功必须带可信完成时间、备份名和 UID，拒绝未来于观察时间的完成时间。保留当前绑定最近确认成功，失败、无新数据和未知不清除、不推进。不要用 observed_at 排序原始运行。
3. 给本人 backup-settings 增加 scheduled 与 last_confirmed_success_at，按草案保留旧字段。验证未上报、重复、乱序、冲突、换盘、越权、错误脱敏、手动与定时互不干扰。仅使用自有隔离数据库，迁移只交源码和回退说明。不要改现场、部署、前端或 Runtime。保持样例文件名，failed.json 缺完成时间与 success.json 作为一次扫描的输入应判未知；另用两个已判定快照测接收顺序。
4. 运行 `python3 -B -m unittest discover -s contracts/r45 -p 'test_*.py'`、中央 `scripts/review/r45/check.sh replay cc498340 HEAD`（从你的工作树调用中央脚本）及 services/lab-policy 下 `go test -count=1 -run 'R45|R21J|R22TwoNewMembers' ./internal/httpapi ./internal/store`。交 SHA、样例、数据库实测与跳过项、docs/reports/W2-R45-BACKUP.md，标明 W3 和 W4 可用的确切结构。

## 转发 W3 · 从解析结果生成回传快照

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 256c4136。解析已合入中央 cc498340，无需重做上轮。对照 /home/jay1an/coder/development/docs/reports/COORDINATOR-R45-TENTH.md 的接口决定和 W2 小节，`git show c52e7d8a:contracts/r45/home-backup-scheduled-v1.md` 是旧草案，以本轮约定为准。可与 W2 并行，先做纯函数和合成序列化测试，等待其固定提交后再联调 HTTP。

同一可信绑定同一扫描仅输出一个 Evaluate 结果。owner_id、pvc_uid、volume 分别取不可变 owner、当前 PVC UID 和 Binding.PVName。不要将缩名后的 Longhorn CR 名当作 PV 名。job_name 按 Runtime 现有生成规则。observed_at 使用本轮扫描时间，不能替代完成时间。success 缺 UID、名称或完成时间时不能报告成功；归属无法核实时不发送。无可靠顺序且绑定可信时发送 unknown 空运行标识。无新数据不伪造备份。failed 不透传 Run.Reason 中可能出现的原始错误，按 W2 小节固定原因枚举映射。不同运行的冲突和已经被替代的观察保持现有测试。

请交包含“同一次扫描”和“多次快照送达”区别的示例，包括失败缺完成时间与成功并存、明确恢复、同刻冲突、手动混入、换盘、PV 和 CR 名不同、错误脱敏。执行中央 `scripts/review/r45/check.sh results HEAD`、`scripts/review/r45/check.sh home HEAD`、`scripts/review/r45/check.sh replay HEAD c52e7d8a` 及模块内 `go test -count=20 ./internal/homebackup`。交独立 SHA、JSON 样例、结果和 docs/reports/W3-R45.md。暂不启用集群采集、网络上报、RBAC 或真实定时任务。
