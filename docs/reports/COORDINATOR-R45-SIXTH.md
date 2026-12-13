# R45 第六次复审

2026-12-14，新加坡时间。W4、W2、W3 可分别转发下列三节并行处理。W1、W5 暂无新增任务。优先修复学生入口。未发布，未访问真实账号、网关、集群或 NAS。

## 转发 W4 · 个人磁盘跳转

沿用 /home/jay1an/coder/worktrees/w4-round6-joint 的 c9a2990，独立提交本次增量，无需等资料库或备份。在你的工作树执行以下命令，先复现再提交复跑。中央已准备好本机离线 npm 缓存，脚本只导出指定提交，不切分支。

```bash
qa=/home/jay1an/coder/development/scripts/review/r45
python3 "$qa/browser.py" HEAD
"$qa/check.sh" portal HEAD
(cd web/lab-portal && npm run typecheck)
```

Chromium 133.0.6943.0 在中央 75b7cbf 和你的 c9a2990 均复现。onboarding 在总览 CPU 卡、申请页 CPU 卡、申请页 ?pool=cpu 直达提示点击“查看个人磁盘”均落到 /storage。Vite 返回 base URL 提示。直接到 /lab/storage 能看到个人磁盘。修 HomeCard.tsx、NewRequestPage.tsx 三处，使用门户路由 Link 并保留 basename、返回历史与预览身份。r45-cpu-entry.test.tsx 当前把错误 href 固定为正确，改为逐一点击并验证实际页面与返回。官方 /templates 与 /workspaces 仍交 Coder，不改成门户路径。保留中央实验室账号说明，不带入资料库或调整视觉。仅交本次 SHA、浏览器及类型/组件测试结果、更新 docs/reports/W4-R45-STUDENT.md，不改现场。

## 转发 W2 · 账号检查与撤权证据

沿用 /home/jay1an/coder/worktrees/w2-round6-auth-evidence 的 07c1b3d。原 8 个冲突样例和 11 个群组样例通过。运行 `python3 /home/jay1an/coder/development/scripts/review/r45/conflicts.py deploy/coder-candidate/r45/conflict-check.py`。新增 uid-redaction 复现错误 JSON 中输出原始 example-uid。修改所有 Nextcloud 结构校验错误，改用序号或脱敏引用，保留退出码 2。README 仍写 lab-users，nextcloud-group-map.json 仍用短名，报告前段保留固定 /tmp 文件名。请原位统一说明，师生按实际 provider GID，委派在本地显式授予和撤销，回调以实际生成地址为准。保留本地应急账号。

中央 target/review-r45.Q8MXYK2w/qa/group-switch.log 末行是切回后仍有两个组，不能据此声称已经移除旧组。请在自建隔离实例实际演示移除，提交可复跑的脱敏命令或脚本及移除前后组集合，再次登录确认。可复用中央 docs/reports/COORDINATOR-R45-REVIEW.md 第三次复审的 prep.sh 及 groups.php。既有 DAV 和应急登录证据无需整套重跑。交独立 SHA、更新后的 docs/reports/W2-R45.md 和测试结果。不碰真实系统。与 W3 的证据调查独立，暂不新增备份接口。

## 转发 W3 · 定时备份运行结果

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 320185c。选卷已合入中央 679d5ed。与 W2、W4 并行。中央 services/lab-policy/internal/httpapi/serve.go 现有 storage claim/report 依赖手动备份 ID，尚不能证明定时运行成功。先在 Runtime 侧用隔离对象验证哪些证据能可靠归属定时任务，给 W2 下一步接口设计提供依据。

请对照已用 Longhorn 版本与本地对象样例，给出任务、当前 PVC UID、卷、备份和运行时间的具体关联字段及来源。以纯解析逻辑或独立测试验证成功、失败、无新数据、未知、重复观察、旧盘、另一用户和同卷手动备份。没有证据时保持未知，不能用计划存在、单个 lastBackupAt 或未见新快照推断成功或无新数据。列出需要的最小只读权限，暂不改变 RBAC、周期、Policy 接口或现场。复跑 `/home/jay1an/coder/development/scripts/review/r45/check.sh home HEAD` 和 `cd services/lab-runtime && GOPROXY=off go test -count=1 -run 'Recurring|R45' ./internal/controller`。提交独立 SHA、脱敏样例、测试及 docs/reports/W3-R45.md 的字段建议，明确哪些需试验卷验证。

## 验收记录

- [W5 原报告](W5-R45-STUDENT.md)仅完成组件和类型检查。统筹复跑 16 项组件测试通过，随后在隔离目录安装 @sparticuz/chromium 133.0.0 与 playwright-core 1.50.1，使用 `python3 scripts/review/r45/browser.py 75b7cbf` 和同命令 c9a2990 两次独立复现上述三处失败。离线脚本用当前工作树的 Git 引用，依赖本机 npm 缓存。浏览器真实运行，身份与工作区均为合成数据。键盘跳过不可用 CPU 后进入标准 GPU，切换就绪夹具刷新后两处创建与键盘均到拦截的 /templates，指南、返回、连接面板及再进入通过，未见资料库入口。没有实际停止或重启工作区。真实启停历史见 [R44](COORDINATOR-R44-LIVE.md)。待 W4 增量合流后在中央复测，再决定发布预检。
- W3 320185c 从 003be01 起的选卷增量合入 679d5ed。标签按用户及 PVC UID 摘要区分，改用窄范围合并补丁。中央定向 Go 测试和 check.sh home 的 4 项均通过，包括已标记旧盘保留及无关前缀卷。未实测物理卷或真实定时备份。
- W2 07c1b3d 暂不合入。原冲突项已通过，新增错误输出检查失败。旧组清除仍缺直接证据。资料库入口继续关闭。
