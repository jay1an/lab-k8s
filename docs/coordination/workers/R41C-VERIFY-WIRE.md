# R41C · 用同一接口联调额外额度与到期回收

中央基线 `0587f87`。已复跑 W2 `562167c`、W3 `e334d95`、W4 `32d3f12`。部分批准、重叠拒绝、无运行实例时配额回落均通过。W4 类型检查及 15 个定向用例通过，包含日常用户进入额外申请表单。

| 尚需修订 | 复测证据 |
| --- | --- |
| 日常资格用户提交额外申请，Policy 仍返回 409 `approval_not_required`。 | 隔离库成员 tier 为 `gpu`，请求实际带 `gpu_scope=tier_extra`。 |
| 停止核验把高级 GPU 计入标准 GPU 的基础占用。 | 标准 GPU 的基础额度已有空余，另一工作区仅占用一张高级 GPU，借用标准 GPU 的工作区仍被判定需要停止。 |
| Runtime 能读取候选，但二次核验仍请求旧路径。 | 真实 W2 响应回放得到 404；仅替换路径后，Runtime 又因实收 `depends_on_extra`、预期 `action` 报响应不完整。 |

证据和探针在 `/home/jay1an/coder/development/target/review-r41-coordinator`。使用 `w2-r41b-review.log`、`w3-r41b-review.log`、`w4-r41b-review.log`、`policy-candidates.json`、`policy-verdict.json` 及同目录两个 `r41b-*_test.go`。这两份 JSON 来自实际隔离 Policy HTTP。

## 统一接口

- 候选沿用 `GET /internal/v1/gpu/extra-expirations`，返回 `{before, items}`，候选包含 `gpu_cards`。
- 停止前核验统一用 `POST /internal/v1/gpu/extra-lease/verify`。请求传齐候选的 `owner_id`、`workspace_id`、`build_id`、`reservation_id`、`grant_id`、`spec_revision`、`namespace`、`expires_at`。Policy 对照最新状态校验。
- 响应沿用 W2 当前的占用和归属字段，增加 `action`，以该次 `spec_revision` 做版本核对。动作为 `stop`、`converted`、`renewed`、`stale`、`no_op`。`converted` 仅表示已实际完成账本转换。运行器只在完整且匹配的 `stop` 决策下进入官方停止流程。续期和已经发出的停止意图有明确先后，保留停机幂等证据。

## W2 先交真实响应

固定在原工作树从 `2047209` 继续。现行 `approval_not_required` 仍用于适用的旧申请，`tier_extra` 走额外申请规则。补同池基础占用、实际转换和版本核对。新增标准基础 1、基础工作区仍运行、临时工作区到期的停止正例，以及只有高级 GPU 被占时标准工作区可转基础的对照。撤销、续期和新构建后的旧候选返回各自实际状态。补工作区本人可见的额外卡数、到期和回收状态。保留此前已通过的部分批准与重叠负例。以真实 Policy HTTP 产出新版候选、核验、申请／批准、成员／工作区响应并带测试。

## W3 接同一接口

原工作树从 `0c2fa29` 继续。可立即按以上固定路径和字段调整，最后用 W2 的实际新响应验收。补回归覆盖响应格式错误、已经续期、观察到新构建、实际基础转换以及已发出停止的恢复场景。隔离测试里用实际 Policy 驱动 Runtime，不再只用 Runtime 自造决策。自动停止沿用默认关闭。

## W4 保留已验页面

原工作树从 `5f85e08` 继续，等 W2 新公开 schema 和真实响应后再接线。确保日常成员新增申请实际返回 201，工作区到期提示取自服务端实测字段，补运行中、到期及回收状态。现有前端正例无需重做。W5 继续等统筹合流提交，现场继续使用 R40。
