# 原 W5：等 W2 小修后，只验同 workspace 多代选择

沿用原验收工作树和分支，不新 worker/worktree，不代改产品，不 sudo/SSH/真实集群/库/Secret，不下载、构建镜像。**等 W2 的 W2-R21U-F.md 与准确小 ref 后执行**。原 R21U 生命周期和 W3 3eb2cb9 接受，不重跑旧矩阵。

先读中央 `docs/reports/COORDINATOR-R21U-REVIEW.md`。你原四状态用例每种状态使用不同 workspace，漏了同 workspace 多 spec_revision。W2 a9e2d56 的 SQL 在 DISTINCT ON 前过滤终态，因而最新 rev2 已 RELEASED 时，仍把 rev1 COMMITTED 下发；这是查询顺序问题。中央 `target/review-r21u/latest-generation.json` 为真实 PG 只读 VALUES 复现，不是业务库修改。

只验修订后的真实 Policy producer/Store：同 workspace 旧有效、新终结时整个 workspace 不下发；旧终结、新有效时只下发新代，build/reservation/revision 精确。包括 RELEASED/EXPIRED 与 COMMITTED/已过 expires_at 但仍 RESERVED，不把时间到期当终结。公共 workspaceViews 和 observation 拒收保护保持。可以给原真实 cmd + 随机 PG fixture 增加第二条 binding，不需要重新搭整套场景。

报告 `docs/reports/W5-R21U-F.md` 写准确 W2 ref、定向正反例和是否通过；公共 HTTP 历史受本机 Coder access 限制的边界如实保留，不能将源码检查说成实际 HTTP 验证。通过后统筹合入两后端、离线构建/续接同一授权阶段，Portal不重建，无需再派全队。
