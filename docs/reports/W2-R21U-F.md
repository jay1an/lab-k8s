# W2 R21U-F：先选最新 binding 代次，再判终态

最小 ref `df4eeb6`。只改 `runtimeWorkspaceViews` 查询顺序：

1. CTE `latest` 先 `DISTINCT ON (workspace_id) ... ORDER BY workspace_id, spec_revision DESC`
   选出每 workspace 最新代；
2. 再 LEFT JOIN 该行 `reservation_id` 的 reservations；
3. 仅当该最新代 reservation 为 RELEASED/EXPIRED 时排除；无关联保留。

不再先 WHERE 排除终态再 DISTINCT，避免最新代已释放却回退旧代有效 binding。公共
`workspaceViews`、观察 fencing、四状态保守语义未改。

## 定向测试（随机 PG，真实 Store）

- 同 workspace：rev1 COMMITTED + rev2 RELEASED → **不下发**；
- 同 workspace：rev1 RELEASED + rev2 COMMITTED → 只下发 rev2；
- 同 workspace：rev1 EXPIRED + rev2 RESERVED（expires_at 已过）→ 只下发 rev2；
- 不同 workspace 四状态原回归仍通过（仅 COMMITTED/RESERVED 可见）；
- RELEASED workspace 的 inactive 观察仍被拒绝。

`go test ./... -count=1` 全绿（`target/W2-R21U-F.log`）。未重跑认证/存储/GPU，无现场/
真实库/Secret/下载。
