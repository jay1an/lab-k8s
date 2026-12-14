# R45 第九次复审

2026-12-14，新加坡时间。W2 身份修订验收通过。W3 上轮失败项通过，新补测发现冲突范围过大。以下两节可并行转发，W2 是下一项工作。门户 80940562 可独立准备现场发布，未部署任何更改。

## 转发 W3 · 只处理影响最新运行的冲突

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 1ee06cf2，不依赖 W2。在你的工作树运行以下命令，先复现，提交后复跑。

```sh
qa=/home/jay1an/coder/development/scripts/review/r45
"$qa/check.sh" results HEAD
"$qa/check.sh" home HEAD
(cd services/lab-runtime && GOPROXY=off go test -count=20 ./internal/homebackup)
```

上轮 TestR45RunOrder 三项及选卷四项已通过，保留。新增 TestR45SupersededConflict 三项实际均返回 unknown，预期是唯一最新的一次成功。见中央 scripts/review/r45/results_test.go.txt。

1. 两条旧运行在 00:00 同刻，01:00 有唯一较新成功。当前遍历 map 时遇到首个相同时间立即返回，可能尚未看到真正最大值。完整比较后只判定最新时间上的冲突。
2. 同 UID 的旧观察同刻冲突，有更新且唯一的明确观察时，结果不应随输入顺序改变。当前 conflicted 标记一旦设置便不再消除。补齐正反排列和更新为失败的对照。
3. 无 RecurringJob 标签的手动备份状态冲突会使本人的有效定时结果变为 unknown。隔离无关记录，保留真实归属矛盾时的保护。不要因修复旧冲突而把真正的最新冲突、运行顺序无法确定或证据不足写成成功。

只改解析、回归及说明，不改 RBAC、周期或线上行为。交独立 SHA、实际输出及 docs/reports/W3-R45.md。W2 在并行准备回传契约，待统筹确认后再接入。

## 转发 W2 · 个人盘定时备份回传契约

沿用 /home/jay1an/coder/worktrees/w2-round6-auth-evidence 的 1dbc7fde。身份修订已合入中央 cd4178b7，无需重做。此项与 W3 的排序修订并行。先完成接口契约和可执行的输入、响应样例测试，实际写入与发布等待 W3 解析通过及统筹核对。

在中央 /home/jay1an/coder/development 对照 contracts/r21/HANDOFF-R21H.md、services/lab-policy/internal/httpapi/{home_backup,serve}.go、web/lab-portal/src/api/home-backup.ts 和组件 BackupSection.tsx。用 `git show 1ee06cf2:services/lab-runtime/internal/homebackup/observer.go` 查看解析输出。现有手动 claim/report 依赖任务 ID 与租约，定时运行没有相应手动任务，不能伪造一个。

请提出最小可兼容的 storage 服务回传和本人 backup-settings 查询增量。区分最近一次定时结果与上次确认成功时间，保留手动 active/latest 含义。列出 owner UUID、PVC UID、卷和任务关联的实际核验来源，无法核验的字段标出缺口。覆盖成功、失败、明确无新数据、未知、重复、乱序、换盘和跨用户拒绝。只对本人公开必要状态和时间，避免透传底层错误、卷名及凭据。明确未知状态和无证据时如何显示，禁止擅自更新成功时间。

交独立 SHA、契约与合成样例、可重复的校验命令和 docs/reports/W2-R45-BACKUP.md。建议在 contracts/r45/ 下放独立测试，运行 `python3 -m unittest discover -s contracts/r45 -p 'test_*.py'` 或提供等价命令。不要覆盖中央现有契约或引入其它分支差异，不操作现场。

## 统筹证据

- W2 1dbc7fde 的客户端和说明合入 cd4178b7。中央 deploy/coder-candidate/r45 与该提交一致。冲突输入 9 项、群组 11 项及受管范围、重复清理、应急账号和越界拒绝通过。
- 从 W2 工作树执行中央 target/r45-switch.xZyNlTI0/recheck.sh。未再手工删除说明字段。隔离 Keycloak 26.8.2 导入通过，回环 Nextcloud 34.0.6.2、user_oidc 8.13.0 实测学生转教师、教师转学生。两次切换最初都有双组，显式清旧组后，首次及重复登录都只保留当前师生组和无关项目组，UID 不变。临时实例已清理。脱敏日志 target/r45-switch.xZyNlTI0/recheck-1dbc7fde.log。测试使用临时凭据和回环回调。正式客户端须按真实实例生成的回调保留一种形式，真实 HTTPS、目录权限和 NAS 待验。
- W3 1ee06cf2 自有解析测试连续 20 次通过。中央 TestR45Evidence、TestR45RunOrder、四项选卷通过。新增三项未通过，解析包暂不合流。上次误报旧成功已修正，本次观察到的是较新结果被旧冲突遮蔽。未实测物理卷。
