# R39D 联合复核与接线任务

固定候选 `36f6838`，含 W2 `15b0b80`、W3 `24b9783`、W4 `e5da1b6` 和三份报告。此前的 `8599d45` 是需求记录。现网仍运行单卡版本。

后续修订已合流到 `eed7b42`，最新验收结果和派工见 [R39F 复核](COORDINATOR-R39F.md)。

隔离 PostgreSQL 验证四张申请可原样提交并部分批准三张。原同池累计、跨等级、长期资格、排期及释放复测通过。门户原有和上一轮目标测试共九项通过，类型检查通过。Terraform 四卡请求及超出模板上限拒绝两项通过。

联合复核确认两个接口接线缺口。实际 `/gpu-types` 在两节点各空闲一张时返回总可用两张，缺少 `max_single_node=1`。门户仍以跨等级余额显示长期资格，且计算时遗漏所选模板上限。统筹用两份组件检查复现，分别错误提供第二张和第三张卡。证据为 `target/review-r39-coordinator/r39d-joint-{http-wire,portal,terraform}.log`，复现源码为同目录的 `r39d-catalog-wire_test.go` 和 `r39d-wire-coordinator-probe.test.tsx`。

## W2 · 完成正式 API 字段

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`。在中央 `36f6838` 的契约上修正自己的交付。`GET /gpu-types` 的 `items[].max_single_node` 为从可信快照计算的单台合格节点最大可用整卡数，过期或无法确认时为 `null`。现有 `available` 保留集群总余量。复用现有已验证节点标签、型号与分配信息，保持保留账本及 Kubernetes 最终准入。两节点各一张时返回 `available=2, max_single_node=1`，可信的单节点四张正例返回四张。

发布给门户的 `creation_options[]` 附带 `max_gpu_cards`，从已经登记的受控模板及其版本取得，使用 W3 的 `tiers.json` 作为已交接的容量资料。模拟 profile 只用于验收数据。`/me/gpu-authorizations.pools` 保留以 `gpu-standard` 和 `gpu-premium` 分别提供的余额。说明申请数量范围与当前可创建剩余的字段口径，前者按申请规则校验，后者按该池已占与有效授权校验。交实际 API 响应样例、隔离库测试和提交。用上述 HTTP 探针覆盖两节点各一张，增加单节点四张、数据过期和旧条目的升级兼容测试。

## W4 · 使用正式字段完成页面计算

沿用 `/home/jay1an/coder/worktrees/w4-round6-joint`，可同时开始。根据中央 `36f6838` 和本文件的字段约定，创建页读取当前池的 `remaining_cards`，并分别受型号聚合可用、`max_single_node` 和当前 `creation_options[].max_gpu_cards` 约束。容量未知时显示未知和适用的限制，跨节点总数不可作为单节点可用量。让长期资格的显示与该池的已占和剩余一致，未来授权保留排期提示。申请页保留服务端认可的整卡范围和部分批准，更新残留的「1–2 张」提示。先用约定开发，等 W2 实际 API 响应到位后联调。复跑上述两个门户探针及普通申请、CPU 入口和既有单卡兼容测试。

## W5 · 固定版本开始隔离验收

沿用原验收工作树，从 `36f6838` 开始。当前可以准备并核对真实 Coder 与 Policy 的隔离环境，验证四张申请部分批准三张后，两个工作区分别请求两张和一张，停止后回收。正式的整链结论等统筹给出 W2/W4 接线修复后的合流 ref，再补测真实 API 输出驱动门户、两节点各一张、模拟单节点四张和模板上限。已有的三项接口复现可直接引用，最终报告 `docs/reports/W5-R39.md` 记录每个验收 ref 和结果。物理 GPU 与真实集群操作留现场验收。

W3 的模板任务已通过本轮 Terraform 复测，容量资料可由 W2/W4 直接使用。本轮工作使用隔离数据和已有工具缓存。
