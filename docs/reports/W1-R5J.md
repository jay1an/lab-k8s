# W1 第五轮联合修订报告：资源来源时间与量值

- 工作树：`/home/jay1an/coder/worktrees/w1-platform-storage`
- 分支：`worker/w1-round5-joint`
- 基线：`coordination-round5-joint-review-v1`（`5643b62`）
- 提交：`fc1e486`（本报告提交在其后）
- 未执行 root、集群写、部署、现网变更；未修改 W2/W3/W4 文件

## 1. 修复

1. **全局来源由逐节点原始时间综合**：`gpu_telemetry`/`metrics` 不再在 HTTP 200 时
   直接标 fresh。只有全部计算节点都有新鲜证据时才 fresh，`observed_at` 取最旧样本、
   `fresh_until` 取最早到期时间；部分节点缺失/过期/未来/重建前样本 → `stale/unknown`
   并给出原因，汇总仍为 null。GPU 与 metrics 的 fresh 均带非空时间，不能用响应时间
   刷新旧样本。
2. **MilliValue 口径**：`cpuMillis` 按 Kubernetes Quantity.MilliValue 向上取整，
   `123456789n → 124m`、`500000n → 1m`；支持 n/u/m、十进制与二进制后缀；非法/负值/
   超 safe integer 仍拒绝而不是计为 0。
3. **物理卡与 allocatable 分离**：新鲜样本能证明的物理卡数保留，即使 device-plugin
   allocatable 因不健康设备更少（2 张物理卡、1 张可分配仍显示 2 张且 complete）；
   样本缺卡/空样本仍为 incomplete、物理卡数 unknown，不硬补索引。
4. 原有 9 个探针修复、gofmt、二进制清理和离线清单保持不变。

## 2. 实际检查（同分支源码）

```sh
go -C services/lab-resources build ./...                  # exit 0
go -C services/lab-resources vet ./...                    # exit 0
go -C services/lab-resources test -count=1 ./...          # exit 0
# 原 9 个统筹探针临时放入后：
go test -count=1 -run TestCoordinatorR5 .                 # exit 0
```

永久回归 `joint_test.go`：`123456789n=124`、`500000n=1`、全局 GPU fresh 必带
raw `observed_at/fresh_until`、缺节点不 fresh、2 物理卡/1 allocatable 保留硬件。

## 3. 真实源码跨服务测试

复用 `scripts/review/r5-cross-service.py`（临时指向本工作树，门户依赖用 development
的 node_modules 软链，运行后移除）：

- 资源服务真实 HTTP + W2 真实进程 + 隔离 PostgreSQL + Caddy 适配 + LiveApi：
  `live_api_normal.resources = {ok:true}`（此前 503），`healthy_resource_values`
  `actual=true`，`w1_gpu_source` 为 `fresh` 且 `observed_at=2026-11-14T07:10:58Z`、
  `fresh_until=07:12:58Z`，`nonintegral_millicpu.cpu_millis=124`，
  `anonymous=401`，`telemetry_outage`/`live_api_partial_sources` 仍保守可用。
- 脚本整体仍退出 1，唯一失败为 `invalid_cursor`：期望 400，实际 503。该路径在 W2 的
  workspaces/cursor 错误映射（`services/lab-policy/internal/httpapi`），属 W2 修复范围，
  本次未改其文件；资源 producer 与 LiveApi 正常路径均已通过。

## 4. 未执行 / 待联合验收

1. 真实集群 Node/Pod/Metrics/collector 未读取；跨服务用的是 localhost fake 上游。
2. 真实 device-plugin allocatable 与物理卡对应、collector 样本完整性仍需现场核对。
3. `invalid_cursor` 503→400 由 W2 修复后，用同一 joint ref 重跑跨服务脚本。
4. 清单 egress ipBlock、镜像 digest 由统筹按现场填写；未 apply。
5. 回滚：回退到 `coordination-round5-joint-review-v1`；服务无状态，无持久数据。
