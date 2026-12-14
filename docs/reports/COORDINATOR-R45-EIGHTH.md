# R45 第八次复审

2026-12-14，新加坡时间。W2、W3 可并行，分别转发对应小节。门户仍可独立准备发布。未访问或写入现场服务、真实用户或卷。

## 转发 W2 · 清理 Keycloak 客户端导入文件

沿用 /home/jay1an/coder/worktrees/w2-round6-auth-evidence 的 f2798d36。撤权脚本已合入中央 dab605c2，角色切换由统筹实测通过。只需修复客户端文件和收拢说明。

统筹使用本机 Keycloak 26.8.2 导入隔离 realm，注入临时凭据时已去掉 _secret，仍报 `Unrecognized field "_callback_note" (class org.keycloak.representations.idm.ClientRepresentation)`。请从 deploy/coder-candidate/r45/keycloak-nextcloud-client.json 移除 _secret 和 _callback_note，把说明移到 README。不提交任何凭据。按实际生成的精确回调选一种路径，保留 S256、fullScopeAllowed=false、专用 mapper 和 Coder 原客户端。同步修正 W2-R45.md 前段同名 GID 表和现有 README，师生按 provider 派生，委派在本地显式管理。报告只保留能区分本地单测和统筹隔离登录的结论。

在你的工作树根目录运行下列命令。最后一条用中央本机缓存、合成身份和临时回环服务，使用你当前文件并替换隔离地址与凭据。不会自动删除自定义字段。只在本机使用，禁止写现场。

```sh
central=/home/jay1an/coder/development
d=deploy/coder-candidate/r45
python3 "$central/scripts/review/r45/stale-groups.py" "$d/remove-stale-groups.sh"
python3 "$central/scripts/review/r45/conflicts.py" "$d/conflict-check.py"
bash "$central/target/r45-switch.xZyNlTI0/recheck.sh"
```

交独立 SHA、测试结果及 docs/reports/W2-R45.md。与 W3 无依赖。

## 转发 W3 · 多次定时备份的先后顺序

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 8c8a53aa。上轮五个证据反例、同 UID 乱序观察及四个选卷用例已通过。新问题在不同备份 UID 之间，见中央 scripts/review/r45/results_test.go.txt 的 TestR45RunOrder。请先复现，提交后复跑。

```sh
qa=/home/jay1an/coder/development/scripts/review/r45
"$qa/check.sh" results HEAD
"$qa/check.sh" home HEAD
(cd services/lab-runtime && GOPROXY=off go test -count=20 ./internal/homebackup)
```

- 旧 Completed 有完成时间，新 Error 只有较晚观察时间。实际选旧成功。若不能可靠确定哪个运行更新，应返回 unknown，不能向成员宣称最近一次成功。
- 仅有较晚 lastSyncedAt 的 Skipped 会被选成最新运行。同步时间无法确定两次运行先后。没有可信运行顺序时不要给出确定的最新备份 ID。
- 同时刻不同 UID 的成功和失败因 Go map 遍历顺序可能返回成功。请处理冲突并测试正反顺序，结果应稳定。补清晰可排序的多次成功、失败后恢复及同 UID 重复观察正例。

明确区分运行时间、状态观察时间和同步时间。统一 README 中 Skipped 同时写成无新数据和未知的矛盾。仅改解析、测试和说明，保持现有 RBAC、备份周期与 Policy 接口。交独立 SHA、测试输出、docs/reports/W3-R45.md，标明真实卷待验。与 W2 无依赖。

## 统筹验收记录

- W2 f2798d36 的 remove-stale-groups.sh 单独合入 dab605c2。9 项冲突检查通过。模拟 OCC 验证只移除旧师生组，重复运行不改成员集合，目标 admin、未给受管范围及越界保留组均拒绝。调用时须从当前 provider 取得两个师生 GID，仅将这两个值传给 MANAGED_GIDS，工具依赖调用方给出的范围。
- 在独立 Keycloak 26.8.2、Nextcloud 34.0.6.2、user_oidc 8.13.0、SQLite 实例上，修正隔离导入副本后以同一合成账号完成下表。每次均重新进行 OIDC 登录，核对回调 303 和用户身份。第一次、第二次执行脚本后分别登录，UID 不变。仅为回环实测，未验证正式 HTTPS 或 NAS。
- W3 8c8a53aa 的原有解析测试和中央 TestR45Evidence 通过。新增三个运行排序反例均复现，暂不合入解析包，不向 Policy 回传。已合入的换盘选卷未受影响。

| Keycloak 资格 | 首次切换后 Nextcloud | 清理后登录 | 再次清理后登录 |
| --- | --- | --- | --- |
| 学生转教师 | 学生、教师、项目组 | 教师、项目组 | 教师、项目组 |
| 教师转学生 | 学生、教师、项目组 | 学生、项目组 | 学生、项目组 |

控制组从临时副本删去两个说明字段后，在第二套全新隔离实例执行 recheck.sh，结果与上表一致，退出 0。脱敏日志 target/r45-switch.xZyNlTI0/recheck.log。两次临时实例已停止并清理，保留复测工具和控制组候选副本。
