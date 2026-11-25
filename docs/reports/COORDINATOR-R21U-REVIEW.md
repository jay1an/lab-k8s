# R21U 复核：W3 接受，W2 只剩最新代查询顺序

2026-11-25。已读取原 W2 a9e2d56/报告47466b3、W3 3eb2cb9/报告7a04661，以及中央未提交 W5-R21U.md；保留 W5 文件不代提交。原四状态、inactive 拒收、旧 UID 代次隔离、本机两轮 Runtime 组合接受。统筹再运行 W3 controller 的 NewGeneration/CurrentPodBlocks/OldObjectBlocks/RejectedObservation/LegacyCache/TerminalWorkspace/R21U 定向测试，实际通过，无下载。

## 一项实际遗漏

W2 的 runtimeWorkspaceViews 在 WHERE 中先过滤终态，再 DISTINCT ON 挑最高 spec_revision。报告“先选最新 binding 再排除其终态”与实现顺序不同。workspace_bindings 主键自 migration 0003 起为 (workspace_id, spec_revision)，同 workspace 可以有多条。

真实 PostgreSQL VALUES（只读事务、合成行、不读写任何业务表）复现：同 workspace rev1→COMMITTED、rev2→RELEASED，当前 SQL 返回 rev1/old-active，预期无行，passed=false。证据为 `target/review-r21u/latest-generation.sql` 和 `latest-generation.json`。凭据仅复用已有受限 helper 的内存/临时受保护 pgpass，未记录值，使用后清理；未改业务数据或 Runtime ConfigMap。

W5 原四状态各是不同 workspace，未覆盖该查询顺序。不能因此宣称整个 R21U 通过，也不为已知缺口先构建/发布镜像。公开历史 HTTP 受其本机 Coder access 未配置限制，原报告如实保留该边界，不能写成 HTTP 通过。

## 最小安排

现在只发原 W2 `R21U-W2-latest-binding-fix.md`：先挑最新代，再看其精确预留状态，并补同 workspace 两代正反例；交小 ref/报告 W2-R21U-F。完成后发原 W5 `R21U-W5-latest-binding-only.md`，只追加该案例验收。W1/W3/W4暂停，不开新worker、不重跑存储/认证/GPU、不做额外 SHA。

通过后统筹合流两个后端并离线构建修订镜像，继续已批准服务修正阶段；Portal不返工。当前现场仍是 R21T 三服务（服务 Ready/HTTPS通过，旧预留观测错误仍未修复上线）；本次没有集群、镜像缓存、Home、账号、额度或网关变更。无需用户现在执行 sudo，也不重新索取同范围发布许可。
