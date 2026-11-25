# 原 W2：R21U 仅补最新 binding 的查询顺序

继续原工作树 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`、原分支，从你的 a9e2d56/报告47466b3继续。只改 Policy 本处及定向回归，不新 worker/分支，不 sudo/SSH/集群/真实库/Secret，不下载或构建镜像。W3 3eb2cb9 已接受，不需要其返工。

统筹已读 W5-R21U：四种不同 workspace 的预留状态、本机生命周期通过。但你报告的“先选每工作区最新 spec_revision，再排除其精确预留终态”，实际 SQL 顺序相反：runtimeWorkspaceViews 先 WHERE 排除 RELEASED/EXPIRED，再 DISTINCT ON，能把旧的有效 binding 重新选出来。schema 0003 允许同 workspace 多 spec_revision。

真实 PostgreSQL 只读 VALUES 复现（没有读写真实业务表）在中央 `/home/jay1an/coder/development/target/review-r21u/latest-generation.sql` 和 `latest-generation.json`：同 workspace rev1→COMMITTED、rev2→RELEASED，当前查询返回 rev1，预期为空。passed=false。

只补以下内容：

1. Runtime 专用查询先按 workspace 选最新 spec_revision，再关联该行的 reservation_id 判断 RELEASED/EXPIRED；最新代终结不能回退到旧代有效记录。公共 workspaceViews 不改，观察 fencing 和未知关联保守语义保持。
2. 随机测试库通过真实 Store 路径补两类同 workspace 多代用例：旧 COMMITTED/RESERVED + 新 RELEASED/EXPIRED → 不下发旧代；旧终态 + 新 COMMITTED/已过 expires_at 但仍 RESERVED → 只下发新代且身份精确。原四状态和 inactive 拒收定向回归保持通过。不要只用静态 JSON 或只测不同 workspace。
3. 给一个小提交、`docs/reports/W2-R21U-F.md`，说明最小 ref 与定向测试结果。不要重跑认证/存储/GPU矩阵或额外 SHA。完成后由用户转交原 W5 的追加提示词；无需等待 W1/W3/W4，也不用改字段/契约。
