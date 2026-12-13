# R45 第五次复审与派工

2026-12-13，新加坡时间。只转发下面 W5、W3、W2 三节，三人并行。W1、W4 等待。未发布、未改真实账号、卷、DNS 或网关。

## 转发 W5 · 学生首次使用验收

沿用 W5 原验收目录。中央仓库 /home/jay1an/coder/development，固定产品 **75b7cbfddd782f94192437b7a5a7ebb46b24acf6**，无需等待资料库或自动备份。中央已合入 W4 的 CPU 就绪判断、下拉框和直达页，已过类型检查和组件回归。请独立验证实际浏览器路径。先在中央用最新脚本执行 `scripts/review/r45/check.sh portal 75b7cbf`。用 `git archive 75b7cbf web/lab-portal contracts` 解到自己的临时目录，复用中央 web/lab-portal/node_modules，使用本地回环 Vite、现有浏览器与合成身份。不要切换中央分支或改产品。

1. 从 /lab/?mode=fixture&persona=onboarding、/lab/requests/new?mode=fixture&persona=onboarding 和带 pool=cpu 的直达页进入。验证卡片、键盘选择和直达页均不会发起创建，下一步确实能打开个人磁盘。检查指南指路、刷新恢复就绪、浏览器返回及已存在工作区入口。
2. 用 basic 验证总览、申请页与选择器进入 /templates，检查官方交接地址。受控拦截外跳，禁止访问现场。用隔离夹具验证已有工作区连接、停止和再次进入，区分仅验证链接、模拟状态与真实启停。核对 GPU 申请入口未被禁用、资料库仍隐藏。真实 CPU 上次结果见 docs/reports/COORDINATOR-R44-LIVE.md。
3. 仅交 docs/reports/W5-R45-STUDENT.md、可重复的验收脚本及脱敏证据路径。写明产品 SHA、浏览器版本、各步预期和实际结果、未覆盖项及能否进入发布预检。不要写真实服务或用户数据，清理自建临时资源。

## 转发 W3 · 换盘后只选新盘

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 **0510073**，与 W2、W5 独立。执行 `/home/jay1an/coder/development/scripts/review/r45/check.sh home HEAD`。前三项通过，新增 TestR45RetainedVolume 失败。旧测试只有一块未带标签的旧卷。中央先执行一次 daily，保留已写的旧标签，再按同一用户同一 claim 名换 PVC UID、PV 和卷。第二次任务仍选择两块卷，因为组仅由用户 UUID 决定。

请让任务只匹配当前绑定，可将不可变绑定标识纳入组名，保持稳定任务名并兼顾长度。验证旧版仅用户组迁移、旧卷保留、新卷精确匹配、source PVC、改频率、禁用和重复执行。禁止为通过测试删除或修改旧卷及其备份。当前 labelPatch 仍复制全部标签并以 lab-runtime 强制 apply，请避免接管无关标签及与已有 PVC 管理字段相互覆盖，验证实际请求内容和资源版本冲突。增加新盘确实被选中且旧盘不选的正反断言。

仅用临时目录和 fake API。运行 `cd services/lab-runtime && GOPROXY=off go test -count=1 -run 'Recurring|R45' ./internal/controller`，独立提交后复跑中央脚本。交 SHA、结果及 docs/reports/W3-R45.md。定时结果回传等接口另行协调，不把计划创建算作成功。

## 转发 W2 · 冲突检查与身份撤权

沿用 /home/jay1an/coder/worktrees/w2-round6-auth-evidence 的 **2dba55f**，与 W3、W5 独立。执行 `python3 /home/jay1an/coder/development/scripts/review/r45/conflicts.py deploy/coder-candidate/r45/conflict-check.py`。原五项退出码正确。新增 Keycloak null 邮箱、null 用户名、纯空格邮箱均错误地退出 0，同邮箱冲突输出原始邮箱。请先验类型再规范化，两侧缺失、非字符串或空白字段明确退出 2。保留冲突退出 1，命令输出仅保留脱敏定位信息。报告改用受限临时目录和完整分页，禁止固定 /tmp 导出文件。仅凭 backend 含 oidc 及同邮箱不能确认同一身份，须核对 provider 与 sub 或按待核冲突处理。

请一并收拢 docs/reports/W2-R45.md 中的同名 GID 表，明确仅师生由插件派生，委派组在本地显式创建核实。上轮只引用统筹旧结果。请交可复跑的隔离撤权操作与实际记录，覆盖师生互转后旧组清除、委派收回、失去师生资格时旧会话及应用密码、应急本地管理员。沿用中央 docs/reports/COORDINATOR-R45-REVIEW.md 第三次复审的 prep.sh、groups.php 与隔离证据，不使用真实数据或服务。交独立 SHA、两个探针输出、撤权前后结果及更新报告。

## 合流与证据

- W4 从 30dd72a 到 c9a2990 的学生增量合入 75b7cbf。保留中央登录说明，排除 async submit 内重复且不会渲染的 JSX，保留实际直达页分支。未带入资料库页面。中央 npm run typecheck 通过，r45-cpu-entry、r45-readiness、guide、r26-pool、r38-create 共 17 项通过。更新后的中央脚本在固定版通过 16 项，两组有重叠。
- W1 e069412 的 deploy/platform/nextcloud 及报告合入 b39b3ac。4 个单测和 6 个独立网关用例通过，含根与中间证书链、错误端口和不可信证书。目录读写来自 W1 隔离证据与统筹第三次复审，未验证真实 NAS。现场 HTTPS、代理、组与目录权限仍待实测。
- W2 群组过滤 11 项通过。W3 已拒绝无关前缀卷。上述新增失败仅在合成输入或 fake API 中复现，均未合流。后续先完成 W5 学生入口验收，再按 W3-R45 的建议协调定时结果回传，资料库单独验收。
