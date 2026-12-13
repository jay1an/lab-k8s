# R45 第四次复审与派工

2026-12-13 新加坡时间，中央基线 `02b8761`。四个分支均有新提交。原失败项通过，新增用例各复现一处阻塞。暂不合流或发布，W5 等统筹指定已合流提交。可以并行转发以下四节，优先 W4、W3。只验证了本地提交、合成数据与回环 API，未访问现场。上次现场记录及隔离登录、DAV 证据见[第三次复审](COORDINATOR-R45-REVIEW.md#第三次复审)。

## W4 首次创建

沿用 `/home/jay1an/coder/worktrees/w4-round6-joint` 的 `a14721a`，独立修复，无需等其他人。中央 `/home/jay1an/coder/development` 的 `scripts/review/r45/portal.test.tsx` 新增申请页下拉框回归。原 11 项通过，新增 basic 通过、onboarding 失败。总览和申请卡片已隐藏创建链接，但 `NewRequestPage.tsx:154` 的 CPU 选项仍可选且直接 assign 到 /templates，带 ?pool=cpu 的页面仍提示直接创建。请让选项、事件处理和直达页共用就绪判断，未就绪时说明对应下一步，保留已有工作区及 GPU 入口。就绪后恢复正常。GuidePage 首次登录保留中央的实验室账号和 VPN 原文，去掉“学校统一身份”。不动排版、资料库或现场，保留本地未跟踪测试。

用未就绪、恢复就绪、正常成员验证下拉操作与直达页。运行 `cd web/lab-portal && npm run typecheck && npm run test -- src/tests/r45-readiness.test.tsx`，独立提交后运行 `/home/jay1an/coder/development/scripts/review/r45/check.sh portal HEAD`。交 SHA、结果及 docs/reports/W4-R45-STUDENT.md。通过后统筹单独合流学生入口，交 W5。

## W3 防止误选个人盘

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint` 的 `1808e29`。不依赖 W1/W2/W4。运行 `/home/jay1an/coder/development/scripts/review/r45/check.sh home HEAD`。正常 daily 和原设置用例通过。新增 TestR45UnrelatedPrefix 指定 vol-home-missing，唯一前缀 vol-home 明确关联另一 namespace/PVC/PV，仍返回 nil，写两次，包括给无关卷打标签。仅 fake API 复现。

请修正 home_recurring.go，不能仅凭唯一前缀选卷。缩名须能由可靠绑定信息验证，缺失、矛盾、歧义均拒绝写入。补同一用户换盘后旧卷不再被同组选择、PVC 来源和已有标签的回归。当前 ApplyObject 用 force=true 提交读回的完整对象，请限定更新字段，避免接管 spec、status、managedFields 或其他标签，验证 UID/版本变化时安全失败。保持原备份和无关任务，核实最小 RBAC。仅 fake API，勿碰真实卷。复跑上面命令及 `cd services/lab-runtime && GOPROXY=off go test -count=1 -run 'Recurring|R45' ./internal/controller`。交独立 SHA、结果及 docs/reports/W3-R45.md。定时结果回传另由统筹协调 W2，此轮不改接口。

## W1 验证完整证书链

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage` 的 `4b38f07`，可独立修网关。原单测 3 项与中央 5 项通过。新增 fullchain 用临时根签中间 CA、中间 CA 签 cloud，OpenSSL 以根为信任锚、显式提供中间证书验证通过，当前 CLI 返回 2。请正确处理 leaf + intermediate PEM，仅信任根库，中间证书不能直接成为信任锚。验证服务器用途、域名、有效期和密钥，补缺中间链与错误链拒绝用例，保持旧主机与输出保护。

在 deploy/platform/nextcloud 运行 `python3 -B -m unittest test_cloud_gateway` 和 `CADDY="$HOME/.cache/coder-notebooks-edge.DnHrznwN/caddy" python3 /home/jay1an/coder/development/scripts/review/r45/gateway.py ./cloud-gateway-plan.py`。仅自有临时目录，不读真实密钥、不改现场。交独立 SHA、测试结果及 docs/reports/W1-R45.md。外部存储仍缺执行证据，可用中央第三次复审的 prep.sh 和隔离本地组验证两个目录只读、委派写、刷新读回与清理。实际挂载等 W2 确认该实例真实组，不能将推算值当作已存在的组。

## W2 账号冲突和撤权

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 的 `1ef0479`，不依赖其他人。中央 groups.php 11 项通过，provider 1 的两项师生 GID 与插件一致。运行 `python3 /home/jay1an/coder/development/scripts/review/r45/conflicts.py deploy/coder-candidate/r45/conflict-check.py`。详细导出三项通过，普通显示名触发 AttributeError，空显示名漏掉同邮箱并退出 0。已核对缓存 Nextcloud 34.0.6 core/Command/User/ListCommand.php，默认只出显示名且限 500。

请将流程改为 `php occ user:list --info --limit=0 --output=json`，Keycloak 完整分页。检查数据结构和缺字段，输入不足时明确拒绝，使用受限临时目录并清理，输出脱敏。区分已有同一 OIDC 身份和本地冲突。删除 env 中已实测失败的 --show，统一为 --output=json。报告中的同名 GID 表与实际不符，白名单只导入师生，委派组须显式创建和核验。补隔离撤权实测，覆盖师生互转清旧组、失去资格、委派撤销及已有会话和应用密码，保留本地应急账号。见中央 /home/jay1an/coder/development/docs/reports/COORDINATOR-R45-REVIEW.md 第三次复审的隔离环境和 groups.php 命令。仅用隔离实例，不操作真实账户或凭据。交独立 SHA、两组探针及撤权结果、docs/reports/W2-R45.md。

## 后续验收顺序

1. 统筹先取 W4 首次创建增量，针对中央契约类型检查。W5 在固定提交用浏览器验证新成员从等待到创建、连接、停止和再进入。继续保留线上版本，发布另核。
2. W3 选卷通过后，按 W3-R45 的字段建议安排 W2 与 W3 对接定时运行结果，分别验证成功、失败、无新数据和换盘隔离，再安排试验卷。计划已创建不能展示为备份已成功。
3. 公共资料仍关闭。待 W1/W2 隔离测试、现场 HTTPS、实际组及两个目录权限通过后再交 W4 接线。视觉改版继续后置。
