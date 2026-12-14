# R45 第十一次复审

2026-12-14，新加坡时间。W2 f3efc80b、W3 1839a3fb 已完成首轮接口与序列化，暂不合流。下列 W2、W3、W4 三节可分别转发，并行处理。门户 80940562 的独立发布准备不受影响。未发布或操作真实数据库、集群、卷和账号。

## 联合验收

中央 /home/jay1an/coder/development 下执行以下命令。

```sh
scripts/review/r45/check.sh replay 1839a3fb f3efc80b
scripts/review/r45/check.sh results 1839a3fb
scripts/review/r45/check.sh home 1839a3fb
python3 -B scripts/review/r45/joint.py f3efc80b 1839a3fb
```

前三条通过。第四条按提交导出源码，使用合成对象生成实际 BuildObservation JSON，经过 Policy 的 HTTP 测试服务和独立 PostgreSQL 16，再以成员身份读取 backup-settings。每次测试均新建并关闭临时数据库。W2 的 R45 存储与接口、R21J、R22 通过，无数据库测试跳过。成功、失败、无新数据、未知四种状态及重复投递均能读回，旧快照被拒绝，同盘后续失败不清除上次成功，手动字段未被改写。以下新增反例失败。该测试未验证现场 Longhorn 采集或真实 HTTP 发送客户端。

## 转发 W2 · 新盘不能继承旧盘备份结果

沿用 /home/jay1an/coder/worktrees/w2-round6-auth-evidence 的 f3efc80b。与 W3、W4 并行。优先处理 internal/store/scheduled_backup.go 与成员查询。先运行下方命令，修订并提交后复跑。固定 W3 旧版时关注 TestR45JointReceive 及 Policy 两个包，TestR45JointEmit 由 W3 修。

```sh
qa=/home/jay1an/coder/development/scripts/review/r45
python3 -B "$qa/joint.py" HEAD 1839a3fb
"$qa/check.sh" replay 1839a3fb HEAD
```

1. 复现顺序为旧盘成功、同一 owner 更换 PV 与 init_pvc_uid、立即 GET、再提交新盘首次失败。立即读取仍显示旧盘 success，之后 scheduled.last_success_at 和 last_confirmed_success_at 仍含旧盘 00:00 成功。当前按 owner 单独取旧记录并继承时间。读取与写入均须关联当前 READY Home 的 owner、PV、初始化 PVC UID。旧绑定快照不得参与新绑定查询、顺序、幂等或上次成功计算。仅换 PVC UID、旧盘延迟重投、缺失初始化证据及同盘失败保留成功均补回归。保留原有手动任务和历史数据。
2. 另一个人的 lab-home 任务名及 unknown 携带虚构 run_id 实测均返回 200。核对 lab-home- 加去连字符 owner UUID 的实际规则，按状态验证运行标识与 UID，拒绝不匹配且不修改结果。同步更新契约、旧 home-daily 测试与 samples 的 run_id、job_name。与 W3 统一 observed_at、completed_at 的 UTC 微秒精度，保证数据库读回后重试仍幂等。
3. 保持 W4 已用公开字段兼容。交独立 SHA、数据库与 HTTP 结果、docs/reports/W2-R45-BACKUP.md。只用隔离数据库，不改现场。

## 转发 W3 · 区分不能上报与结果未知

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 1839a3fb。与 W2、W4 并行。固定 W2 旧版时关注 TestR45JointEmit，Policy 的换盘失败由 W2 修。提交前后运行以下命令。

```sh
qa=/home/jay1an/coder/development/scripts/review/r45
python3 -B "$qa/joint.py" f3efc80b HEAD
"$qa/check.sh" results HEAD
"$qa/check.sh" home HEAD
(cd services/lab-runtime && GOPROXY=off go test -count=20 ./internal/homebackup)
```

1. BuildObservation 遇到 Binding.Volume 指向其他卷、卷 owner 明确冲突、未选中当前任务组时均返回可发送的 unknown。请对无法确认归属的输入返回错误并阻止发送。绑定可信但没有可判定的运行时仍允许 unknown；不能让忽略无关手动记录影响正确结果。核对任务名、当前 PVC 绑定组与 Runtime 生成逻辑，测试夹具同步。
2. 扫描时间 02:00:00.200Z 经 Format(time.RFC3339) 变为 02:00:00Z，早于合法完成时间 02:00:00.100Z。请与 W2 统一 UTC 微秒精度，保留小数秒并验证完成不晚于扫描。补同秒两次扫描、缺少可信时间及非法未来完成的用例。不得展示原始错误。
3. 交增量 SHA、测试和 docs/reports/W3-R45.md。本轮不启用网络发送、集群采集或真实定时任务。

## 转发 W4 · 个人磁盘页显示定时备份结果

沿用 /home/jay1an/coder/worktrees/w4-round6-joint 的 08d4a3fe。可立即使用 `git show f3efc80b:contracts/r45/home-backup-scheduled-v1.md` 的成员响应部分和 `git show f3efc80b:contracts/r45/samples/settings.json` 做合成测试。W2 正在修换盘隔离，正式联调等统筹固定提交。仅改 src/api/home-backup.ts、src/components/BackupSection.tsx 和相关测试，保持排版主题，不接资料库、不发布。

- GET /me/home/backup-settings 新增可选 scheduled 与 last_confirmed_success_at。区分最近一次定时结果、定时上次确认成功和原手动 active/latest。使用服务端时间，observed_at 只表示检查时间。失败时保留此前确认成功的时间；no_new_data、unknown、计划开启或目标可用均不能宣称新备份成功。未有结果、自动备份关闭、旧接口缺少新字段要有清楚且兼容的文案。服务端返回空值或换账号、换盘后不能保留旧成功。
- 保留手动备份、频率修改和列表。只显示成员可理解的信息，不展示内部标识或原始错误。覆盖四状态、首次无记录、失败后恢复、关闭、旧接口和刷新后清空。执行 `cd web/lab-portal && npm run typecheck && npm run test -- src/tests/home-backup.test.tsx`，提交后复跑中央 `/home/jay1an/coder/development/scripts/review/r45/check.sh portal HEAD`。交独立 SHA、测试及 docs/reports/W4-R45-BACKUP.md。
