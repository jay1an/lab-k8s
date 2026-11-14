# W2 R5J 报告：错误映射、数字边界与真实 W1 联调

分支 `worker/w2-round5-joint`，工作目录 `/home/jay1an/coder/worktrees/w2-round5-joint`，
基线 `coordination-round5-joint-review-v1`（`5643b62`）。未执行 root、集群写、现网迁移或部署。

## 1. 修复

### 1.1 错误映射

`mapReaderError` 现在按 sentinel 判断：

| 上游错误 | 公开响应 |
| --- | --- |
| `coder.ErrNotFound` | 404 `NOT_FOUND` |
| `coderaccess.ErrInvalidRequest` | 400 `VALIDATION_FAILED` |
| 其他/凭据失败/畸形数据 | 503 `UNAVAILABLE` |

不改 W3 包，只用 `errors.Is` 识别其公开 sentinel；不把错误字符串当接口。

### 1.2 数字与 null 边界

此前 `checkSnapshotPresence` 只查键存在，Go 把 `null` 解码成 0。现在对 raw JSON 做
**类型 + 可空性**校验：

- 必填数字（`node_count`/`ready_node_count`、所有向量的 `cpu_millis`/`memory_bytes`/`gpu_cards`、
  `usage` 的两个字段、GPU 的 `index`）必须是 JSON number；`null`、字符串、布尔都拒绝。
- 可空数字（`eligible_node_count`/`physical_gpu_count`/GPU 显存与利用率）只允许 number 或 null。
- 可空对象（`summary.allocated/remaining/usage`、node 同名字段）整体可以是 null；
  但对象一旦出现，其内部字段必须齐全且非 null。
- 必填对象（`capacity`/`allocatable`）不得为 null；可空布尔/字符串同理。
- `isNumber`/`isString`/`isBool` 先判 null——`json.Unmarshal(null, &T)` 会静默成功，
  这是本次三个探针漏过的根因。

## 2. 回归证据

### 2.1 统筹探针

```sh
cp scripts/review/policy-r5f-boundaries_test.go.txt services/lab-policy/internal/httpapi/zz_boundaries_test.go
go test -count=1 -run TestCoordinatorR5F ./internal/httpapi
# PASS（null_capacity_cpu / empty_allocated / null_gpu_count 三个子场景）
```

`run-r5-probes.py --section resources` 与 `--section policy` 均 **exit 0**（原 24 项未回退）。

### 2.2 本模块测试

```sh
go test -count=1 ./...     # 108 项 PASS，exit 0
go vet ./...               # 通过
gofmt -l ./cmd ./internal  # 空
```

新增正式回归：`TestNumericNullAndMissingRejected`（6 个结构/类型用例）、
`TestInvalidCursorMapsToBadRequest`、`TestOtherUpstreamErrorsStay503`。

### 2.3 真实 W1 + 真实 Policy 联调

使用统筹 `r5-cross-service.py` 的 policy 部分（去掉需要 W4 `node_modules` 的 TypeScript
打包步骤，其余原样）运行真实 `lab-resources` 与 `lab-policy` 二进制 + 隔离随机 PG：

| 场景 | 预期 | 实际 |
| --- | --- | --- |
| 全部来源健康，资源快照 | 200 | **503**（W1 全局 `gpu_telemetry` 报 fresh 但时间为 null；W2 正确拒绝） |
| 本人工作区列表 | 200 | 200 |
| 六种连接能力 | 200 | 200，schema/format PASS |
| 其他 owner 的连接 | 404 | 404 |
| 非法 cursor | 400 | **400**（本轮修复） |
| 无会话 | 401 | 401 |
| 停止后连接 | 200，ready=0 | 200，ready=0 |
| 遥测故障部分数据 | 200，unavailable | 200，unavailable |
| 非整毫核 CPU | 124m | `usage=null`（W1 解析问题） |

结论：**cursor 与错误映射已关闭**；资源 503 与非整毫核仍取决于 W1 修复，不能由 W2 放宽
fresh 语义掩盖。

产物在 `target/review-round5/cross-service-policy/results.json`（忽略目录）。

## 3. W4 LiveApi

`r5-cross-service.py` 的完整链路需要 `web/lab-portal/node_modules`（esbuild），本 worktree
未安装，脚本在打包步骤失败。W2 侧三条公开路径与 schema 已由上述真实 HTTP 验证；
W4 可在共同 ref 上按其 `npm ci` 环境直接复用同一脚本得到 `live_api_*` 结果。
未执行项：真实 LiveApi 往返（依赖 W4 环境）、真实 PTY/IDE（现场）。

## 4. 未执行 / 待最终 ref

1. 在 W1 修复后的最终合成 ref 上重跑 `r5-cross-service.py`，期望资源 200 与 CPU=124m。
2. 完整 LiveApi（W4）。
3. 真实 Coder/Kubernetes/PTY 现场验收。

## 5. 回滚

本轮只改 `internal/httpapi` 的校验与错误映射，无 schema、配置或迁移变化。
回滚到 `5643b62` 即恢复旧行为；新增测试随代码回滚。
