# R48 保存与撤回

中央 /home/jay1an/coder/development，基线 c0986c63。先看中央 AGENTS.md、CONTRIBUTING.md、docs/STATUS.md 和 docs/reports/COORDINATOR-R47-LIVE.md。A 为 deploy/coder-candidate/r45/thesis/lab_papers。两人并行，按此约定开发，不等另一方。只改各自工作树，保护既有改动，禁止访问生产、sudo、真实用户数据、集群和 NAS，不推送。报告写在各自 docs/reports/W编号-R48-PAPERS.md，列提交号、变动、测试命令退出码、未测边界。中央合流验收。

现象见 A/js/r46/workspace.js 的 review 提示与 A/lib/Controller/V2Controller.php 的 actions。学生误提交后不能自己改。允许本人在导师作出决定前撤回，保留同一论文、版本、附件、元数据、导师和历史。review 时本人新增 actions 中的 withdraw。POST /api/v2/papers/{id}/withdraw 携带 revision，沿用 CSRF 与现有返回格式，成功返回最新 draft DTO，revision 加一。撤回前原送审内容保持只读。撤回后退出导师待审，改完主动重新提交。审核通过即锁定，含待接收、归档失败及已归档，不能原位改动。退回补交仍可编辑。归档后仅允许既有的新版本流程。无新存储路径或角色扩权。旧 R47 待审记录同样适用。未授权拒绝，过期修订或状态竞争返回 409，禁止自动重试。
