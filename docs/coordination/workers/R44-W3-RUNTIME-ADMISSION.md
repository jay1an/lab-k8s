# 发给 W3 · 新成员准入、开发出网和 GPU 到期回收

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint`，以中央 `3b63ba93ef4a4236a518da975170ac6d6bf0a96a` 为对照。与 W1/W2/W4 并行。先读 `AGENTS.md`、`docs/reports/COORDINATOR-R43-REVIEW.md`、`docs/reports/COORDINATOR-R41-LIVE.md` 和 `deploy/lab-runtime/`。现网 Runtime owner 参数、3 个 webhook 和 2 个静态策略均为 4 个精确 UUID。

1. **先交首个 CPU 成员的准入操作单和预检。** 以 W2 通过 OIDC 验证的 Coder UUID 为唯一输入，在保留四个现有 owner 的前提下渲染该成员的最小增量。核对 Runtime、3 个 webhook、2 个静态准入规则、承载 CPU 的活动模板与每人命名空间。步骤覆盖参与组件更新顺序、Runtime 就绪、namespace readiness、已有成员不变、失败回退和可重复运行。用隔离 UUID 验一个新普通成员，以及重复、漂移和范围外成员。现场增量和 Runtime 滚动更新由统筹执行。
2. 把 R43 临时 HTTPS 试点完善成可撤销的工作区权限候选。使用精确 owner/workspace 选择、明确有效期、原规则对照及按 UID 清理。验证 CPU/T4 正例，另一账号及同账号未授权工作区负例，继续排除管理面、NAS 管理、metadata、未批准私网。保留默认工作区隔离。线上第一位 CPU 成员仍走默认网络规则。
3. 以 R41 实卡证据为基线，准备临时 GPU 试点扩围方案与观测。验证借卡到期只停对应构建、双卡整体停止、Pod 退出后释放，以及基础卡工作区继续运行。为统筹提供可单独回退的部署/范围方案。共享 Runtime 上的正式扩围等待固定版 W5 验收与现场实卡对照。

交付 `docs/reports/W3-R44.md`、最小开通操作单和独立的出网／GPU 候选。第一项尽快单独交付；后两项的准备和测试可与首个 CPU 成员验收并行。
