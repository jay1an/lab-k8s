# W5 R21U-F：同 workspace 多代次选择复验

2026-11-25，新加坡时间。W2 小 ref **`df4eeb6`**（报告 `57edf18`/`docs/reports/W2-R21U-F.md`）。W3 `3eb2cb9` 按 R21U 已接受，未重跑生命周期矩阵。

真实 `cmd/lab-policy` + 随机 PG；同 workspace 插入两条 spec_revision binding，脱敏 fixture，不用 fake 静态 JSON。

## 修订后的真实 desired

| workspace | rev1 | rev2（最新） | desired |
| --- | --- | --- | --- |
| `7100…0001` | COMMITTED | **RELEASED** | **整个 workspace 不下发** |
| `7100…0002` | EXPIRED | **RESERVED（expires_at 已过）** | **只下发 rev2** |

真实进程返回该用户唯一 workspace：

```json
{"id":"7100…0002","spec_revision":2,
 "build_id":"b2000000-…0002","reservation_id":"61000000-…0004"}
```

build/reservation/revision 精确为 rev2；`EXPIRED` 旧代不回落，`RESERVED` 虽时间已过仍保留（时间到期≠终结），`RELEASED` 最新代则整 workspace 隐藏。库中 4 条 binding 保留。

## Store 定向

```bash
go test ./internal/store -run "TestRuntimeLatestBindingIsSelectedBeforeTerminalFilter|TestRuntimeDesiredExcludesOnlyTerminalReservations"
# PASS
```

前者覆盖同 workspace rev1 COMMITTED/rev2 RELEASED → 无、rev1 RELEASED/rev2 COMMITTED → 只 rev2、rev1 EXPIRED/rev2 RESERVED → 只 rev2；后者保留不同 workspace 四状态与 RELEASED inactive 观察仍拒收。

查询顺序为 `DISTINCT ON (workspace_id) ORDER BY spec_revision DESC` 先选最新代，再 LEFT JOIN reservation 排除该代 RELEASED/EXPIRED；不再先过滤终态回退旧代。公共 `workspaceViews` 与 observation fencing 未改。

## 边界

本机未配置 Policy 的 Coder access，公开 `/workspaces` HTTP 仍为 `coder_access_not_configured`；公共历史“未丢”以库中 binding 保留 + 共享视图代码未改表示，不冒充 HTTP 验证。W3 生命周期与现场两轮健康按已有/统筹结论，不重跑。

## 结论

同 workspace 最新代选择修复通过：最新终态整条不下发，旧终态/新有效只下发新代且 identity 精确，RESERVED 过期时间不被误终结。公共 HTTP 历史留现场复核。
