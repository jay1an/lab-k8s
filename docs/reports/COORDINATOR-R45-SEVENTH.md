# R45 第七次复审

2026-12-14，新加坡时间。只转发下方 W2、W3 两节，两人并行。W1、W4、W5 暂无返工。门户已通过本机发布预检，可独立准备现场发布。此次没有访问或写入真实账号、服务、集群、NAS。

## 门户验收

W4 的 08d4a3fe 增量合入 **80940562ee5caf4d72b481ad7e13c83e8858f53a**。中央先前已去掉重复的 submit 内渲染，本轮保留该处理。两版均运行 Chromium 133.0.6943.0，三处入口均实际到达 /lab/storage，显示个人磁盘标题且能返回。键盘跳过不可用 CPU 进入标准 GPU，就绪夹具刷新后卡片与键盘交接到拦截的 /templates，指南、已有工作区连接面板与刷新均通过。合成身份与工作区，没有真实启停。

```sh
cd /home/jay1an/coder/development
python3 scripts/review/r45/browser.py 80940562
scripts/review/r45/check.sh portal 80940562
```

中央 16 项回归、类型、两份契约检查及生产构建通过。固定提交导出至 target/r45-preflight.msSy2RbM，日志 production.log。生产构建关闭 fixture，启用运行时 IdP，使用 coder.lab.apple1ab.site、*.apps.lab.apple1ab.site、https://idp.lab.apple1ab.site/realms/lab-candidate。Vite 回环预览逐字节核对首页、个人磁盘、CPU 直达页、指南、工作区、构建元数据、JS 和 CSS，8 项均 200。未构建或导入现场镜像。下一步由统筹在发布窗口核对当前镜像、域名、身份配置及回退版本，按 R40 经验验证镜像内非特权 Nginx 静态资源可读，单独发布门户并复查。不能把本次 Vite 结果当作现场 Nginx 验收。

## 转发 W2 · 限定撤权范围

沿用 /home/jay1an/coder/worktrees/w2-round6-auth-evidence 的 7a224da3。中央 5fa62070 仅合入 f030c5b0 的 deploy/coder-candidate/r45 候选，群组 11 项、冲突 9 项通过。未纳入 remove-stale-groups.sh。请先在工作树运行下列模拟命令，不使用真实账号。

```sh
qa=/home/jay1an/coder/development/scripts/review/r45
python3 "$qa/stale-groups.py" deploy/coder-candidate/r45/remove-stale-groups.sh
python3 "$qa/conflicts.py" deploy/coder-candidate/r45/conflict-check.py
```

模拟用户同时有 student、teacher 和 unrelated-project，保留 teacher 时实际只剩 teacher。脚本遍历所有组，可能误撤本地无关权限。改为仅处理已确认受管的师生 GID，以 MANAGED_GIDS 指明受管范围，KEEP_GIDS 仅用于该范围内保留。范围缺失、保留值越界、读回异常或目标为应急账号时拒绝修改。不得顺带移除项目、资料委派或站点管理组。使用结构化解析，避免 shell 分词、通配符与固定临时文件，失败明确返回，验证前后集合及重复执行。

在自建隔离实例补交真实角色切换、清旧组、再次登录后的脱敏组集合和可复跑步骤。中央 target/review-r45.Q8MXYK2w/qa/group-switch.log 只证明仍有双组，不能写为已清除。没有实测就标待验。依照中央 docs/reports/COORDINATOR-R45-REVIEW.md 的 prep.sh。交增量 SHA、测试和 docs/reports/W2-R45.md。独立于 W3，不碰现网。

## 转发 W3 · 防止将不完整证据记成成功

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 2a167710，独立于 W2。运行以下命令，提交后复跑。中央脚本按提交导出，在隔离目录借用你当前的 base 和 backup 测试夹具。

```sh
qa=/home/jay1an/coder/development/scripts/review/r45
"$qa/check.sh" results HEAD
"$qa/check.sh" home HEAD
```

原 homebackup 五组用例通过。新增五项均失败。当前 PVC UID 缺失、绑定卷指向旧卷、任务 owner 缺失、备份 owner 与任务冲突这四种情况都返回 success，普通 Skipped 返回 no_new_data。请在 services/lab-runtime/internal/homebackup 校验当前绑定与身份归属，证据缺失或冲突时保持 unknown。只有明确无新增数据的证据才允许 no_new_data，不能把泛化跳过当作无变化。区分同步时间与真实完成时间，核对同 UID 不同状态乱序观察，补可靠正例，保留人工备份隔离。不要假设合成标签已在真实 Longhorn 得到验证。

只动解析与测试，gofmt 后运行 `cd services/lab-runtime && GOPROXY=off go test -count=1 ./internal/homebackup`，交独立 SHA、样例及 docs/reports/W3-R45.md。暂不写 Policy、RBAC、真实卷或改变备份计划。中央 679d5edb 已合入的选卷逻辑保持独立。解析通过后再协调 Policy 回传和试验卷验证。
