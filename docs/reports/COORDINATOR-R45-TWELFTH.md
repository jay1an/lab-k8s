# R45 第十二次复审

2026-12-14，新加坡时间。W3 44bd8dac 的快照生成已合入 **4a35c4ec**。W2 6358fc69 和 W4 ddc978c3 暂未合流。下列三节可分别转发并行执行。没有部署、修改现场数据或启用真实采集。

## 统筹联合验收

在中央 /home/jay1an/coder/development 执行：

```sh
python3 -B scripts/review/r45/joint.py 6358fc69 4a35c4ec ddc978c3
scripts/review/r45/check.sh replay 44bd8dac 6358fc69
scripts/review/r45/check.sh results 44bd8dac
scripts/review/r45/check.sh home 44bd8dac
scripts/review/r45/check.sh portal ddc978c3
```

- 第一条将 Runtime 生成的 JSON 送入 Policy 测试 HTTP 服务，使用独立 PostgreSQL 16 及测试成员会话读取设置。第三个提交参数可选，指定后将五组 GET 原始响应在临时目录回放给门户 Vitest。组件测试使用合成身份和模拟 API，不代表真实浏览器或物理卷实测。因下述失败，联合命令整体退出 1。
- W3 归属冲突、组未选中、错误卷及小数秒回归通过。中央 homebackup 20 次通过。契约回放、解析及选卷均通过。W2 R21J、R22、R45 自测通过。四种状态、重复与旧投递、手动字段兼容、新盘首次失败后不继承旧成功均通过。换盘后第一次上报前的查询仍有问题。
- W4 类型检查和首次使用回归 18 项通过。备份组件原 8 项及回放五组实际响应通过，旧接口新增反例失败，共 13/14。门户独立候选 80940562 不含本批定时结果展示。

## 转发 W2 · 换盘后立即查询

沿用 /home/jay1an/coder/worktrees/w2-round6-auth-evidence 的 6358fc69，独立修复。中央 /home/jay1an/coder/development 已更新 scripts/review/r45/receive_test.go.txt。请在你的工作树复现，提交后复跑。

```sh
qa=/home/jay1an/coder/development/scripts/review/r45
python3 -B "$qa/joint.py" HEAD 4a35c4ec
"$qa/check.sh" replay 4a35c4ec HEAD
```

写入端已重置不同绑定的历史，但报告所述的查询 JOIN 没有出现在提交中。internal/store/scheduled_backup.go 的 HomeBackupScheduled 仍只按 owner_id 读取。旧成功快照存在时，仅换 init_pvc_uid 或同时换 PV 和 PVC，立即 GET 仍返回 success 和旧的 last_confirmed_success_at。请在查询时核对当前 READY Home、owner、非空 PV 与 init_pvc_uid，绑定不符或缺失时按无定时记录处理，不能等下一次上报才清理展示。保持同盘失败保留上次成功、手动字段及历史不变。

另有 failed-mismatched-uid 实测 200，当前只验前缀。failed 带 backup_uid 时按实际 UID 精确核对 run_id，没有可信标识时按契约不构造 ID。补正反例并同步 contracts/r45 的任务名、样例、状态规则。只用临时数据库，交增量 SHA、真实测试结果和更正后的 docs/reports/W2-R45-BACKUP.md，勿操作现场。

## 转发 W4 · 旧接口的成功时间

沿用 /home/jay1an/coder/worktrees/w4-round6-joint 的 ddc978c3。当前服务端可能只有 last_success_at，旧接口样例中该值为 2026-12-12T00:00:00Z。BackupSection 同时显示手动备份成功时间和整体“尚无已确认成功”。请在缺少 last_confirmed_success_at 时隐藏整体行或明确说明只能看到手动记录；不推断定时成功。区分字段缺失、显式 null 和有值。保留现有手动操作、四种状态与关闭提示。补旧接口有手动成功的回归。

```sh
qa=/home/jay1an/coder/development/scripts/review/r45
python3 -B "$qa/joint.py" 6358fc69 4a35c4ec HEAD
"$qa/check.sh" portal HEAD
(cd web/lab-portal && npm run typecheck && npm run test -- src/tests/home-backup.test.tsx)
```

提交后运行。第一条固定 W2 旧版仍会因 Policy 反例退出 1，检查末尾门户 14 项及类型检查。联合测试在临时副本向 home-backup.test.tsx 追加 display.test.tsx.txt。无需等待 W2。只交本项 SHA、测试、docs/reports/W4-R45-BACKUP.md，不改主题、不发布。

## 转发 W3 · 接入隔离采集与上报测试

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 44bd8dac。序列化已合入中央 4a35c4ec。请参考中央 /home/jay1an/coder/development 的 scripts/review/r45/emit_test.go.txt、services/lab-runtime/internal/controller/home_recurring.go、home_backup.go 及 `git show 6358fc69:services/lab-policy/internal/httpapi/scheduled_backup.go`。独立完成下一步隔离联调，暂不启用正式控制循环或改 RBAC。

用 fake Kubernetes API 及本机回环 HTTP 测试从当前 Home、PVC、PV、Volume、RecurringJob 和 Backup 对象读取证据，调用已合入的 BuildObservation，每个可信绑定每次扫描仅发送一份结果至 POST /internal/v1/storage/home/backups/observations。复用现有 storage 身份与客户端，禁止使用普通 runtime 身份兜底。验证实际 owner 与 PVC UID 派生组、PV 名与缩名 CR 区分、手动记录混入、旧盘、未知和失败。绑定缺失或读取不完整时不覆盖已有快照，区分成功读取空列表。覆盖重试使用相同观测时间、409 和服务不可用。记录真实 Longhorn 标签来源仍待核验的字段，不把模拟对象当作物理卷结果。不要改启停、备份周期、集群或 NAS。

运行中央 `scripts/review/r45/check.sh results HEAD`、`scripts/review/r45/check.sh home HEAD` 和模块内 `GOPROXY=off go test -count=1 ./internal/homebackup ./internal/controller ./internal/policy`。交独立 SHA、测试及 docs/reports/W3-R45.md。可与 W2、W4 并行，实际启用等联合验收。
