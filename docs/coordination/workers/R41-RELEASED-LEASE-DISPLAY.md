# 发给 W2 · R41 停止后显示临时卡已释放

沿用 W2 原工作树，以生产已发布的 `86bddf1` 为固定基线。生产试点已验证到期只停借卡工作区且 GPU 确实归还。复现证据在中央 `target/prepare-r41-86bddf1.zWQWSb7z/checks/live-expiry.json` 和 `live-post-trial.json`。停机后成员工作区列表返回 200，但该工作区遗漏 `extra_state`。Policy 核验已确认账本释放。

检查 `services/lab-policy/internal/httpapi/resources.go` 中 Coder 最新 build 与已登记启动绑定的核对。Coder stop build 有新的 ID，而该构建所停止的启动绑定与已释放预留仍以启动 build 记录。对可信同 owner、同 workspace、已确认停止且明确归属于被停止启动构建的历史，只读返回安全的 `extra_state=released`。使用官方 Coder 可核验构建历史和 Policy 的匹配预留。保持运行中或新启动的工作区只读取当前构建的资源证据。对于新构建失败、跨账号、历史不完整及不匹配的绑定保持未知。范围只涉及成员工作区列表读路径，保持停止、账本释放和授权行为。

覆盖反例为 A 同账号仍运行、B 的新 stop build ID 与旧 start ID 不同且已经 RELEASED、B 重新启动、跨账号绑定、无可信停止历史。用隔离 PostgreSQL 与真实 HTTP handler 验证。提交代码和报告，并记录用例命令与返回字段。由统筹合流复测，现网变更另行执行。

## 复审补项 · 发给 W2

从 `1bf95c1` 继续。统筹把该提交叠到上线版 `86bddf1` 后，W2 测试通过。对生产 `r22b` 已停止的借卡工作区做只读检查，官方 Coder 返回 `latest_build.transition=stop`、`latest_build.status=stopped`、`latest_build.job.status=succeeded`。当前适配器把外层 status 传进列表分支，分支要求 `succeeded`。将实测外层状态放入原 HTTP 用例后，接口仍 200 且遗漏 `extra_state`。见中央 `target/review-r41p.AwAi6KhW/` 的 `live-coder-build-shape.json`、`worker-tests.log` 和 `live-wire-replay.log`。

按真实的外层状态和内层 job 状态确认停止成功。通过官方构建历史证明该 stop 所停止的 start build 与 Policy 启动绑定一致。仅有相同模板版本和 owner 不足以建立关联，因为不同启动构建可复用模板版本。补充真实 Coder JSON 解析与 HTTP 列表正例，并加入同模板旧绑定但中间已有更新启动、最新停止未完成或失败、历史缺失、重启后仍有旧释放记录四类负例。旧释放记录只在可信停止历史关联正确时可见。测试范围保持原读路径，使用隔离数据库。

## R41Q 复审修订 · 发给 W2

在原分支继续修订 `c924c97`。统筹将 `1bf95c1` 和 `c924c97` 叠到生产基线 `86bddf1`，用实际 Coder 响应、实际 `coderaccess.Client`、Policy HTTP 接口和独立 PostgreSQL 复测。现网 Policy 只读凭据读取 workspace 和 builds 均为 200。真实的 `#2 stop/stopped/job.succeeded ← #1 start/running/job.succeeded` 返回 `extra_state=released`，门户组件测试能显示「已释放」。同模板重启后，两次读取都已看到 `#3 start` 时，旧字段不会出现。以下四个回归场景各返回了旧 `reservation_id` 与 `extra_state=released`。

| 现有失败 | 通过条件 |
| --- | --- |
| 工作区快照仍是 `#2 stop`，随后读取的历史已出现 `#3 start` | 最新历史与快照不一致时省略旧授权字段。 |
| `#4 stop` 的历史只返回 `#4` 和旧绑定 `#1` | 上一构建编号必须严格等于 `stop.build_number - 1`。 |
| 相邻且与绑定同 ID 的历史项 `transition=stop` | 上一构建必须是已成功完成的 `start`。 |
| 相邻历史项 ID 匹配，workspace 或 owner 不匹配 | 停止与启动记录的 `workspace_id`、`workspace_owner_id` 均须匹配已验证的工作区与账号。 |

本机证据在 `/home/jay1an/coder/development/target/review-r41q.FduPinXk/`。用其中的 `live-wire.json` 与 `source/services/lab-policy/internal/httpapi/coordinator_r41q_wire_test.go` 复跑，给 Go 测试提供 `R41Q_LIVE_WIRE` 和隔离 `LAB_POLICY_TEST_DSN`，运行 `go test -v -count=1 ./internal/httpapi -run '^Test(CoordinatorR41QLiveCoderWire|R41PStoppedBuildShowsReleasedLease)$'`。保留同模板重启、已失败停止、空历史及完整后续停止的已有通过结果。把强校验加入原列表读路径，避免任何账本写入或停止行为改动。交付产品提交和测试命令，等待统筹复测再合流。
