# R39D · 单卡部署与多卡复核

2026-12-07。多卡评审版本 `a513f7d`，已合流 W2 产品 `379d430`、W4 产品 `3d62b06`，W3 模板沿用 `f543614`。

- 单卡门户镜像 `24e8371c…` 已滚动更新且就绪。用现有测试成员验证通用申请页、标准 GPU 直达页、CPU 创建入口均返回 200，线上构建元数据与 `620c193` 一致。标准 GPU 申请每次一张，只填时长和用途。申请交互由定向组件测试覆盖，线上检查为登录后的 HTTP 验证。
- 多卡 Policy 既有目标检查 14 项通过，包含同池旧工作区占用、账号硬上限、未来授权重叠、两卡申请、两工作区累计和停止释放。新增复现中，一张已占标准卡错误地耗尽独立的一张高级卡授权，响应为 `QUOTA_EXCEEDED/grant_concurrency`。具备长期标准资格的账号，若留有未生效、已过期或已撤销的临时授权，也会被错误拒绝。
- 多卡门户既有目标检查 5 项通过。两个新增组件用例失败：具备长期资格且没有临时授权的账号显示剩余 0 张；未来的一张授权先于有效的两张授权返回时，创建页只给一张。
- 多卡控制服务及模板仍待联验。证据在 `target/prepare-r39-portal/live-verification.json` 和 `target/review-r39-coordinator/r39d-{engine,policy,portal}.log`。

## W2 · 先修准入与查询口径

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，以中央 `a513f7d` 为参考，产品起点 `379d430`。修正 `services/lab-policy/internal/engine/policy.go` 的等级授权累计。使用所请求等级的已用和预留，包含同池历史授权正在占用的卡，保留账号硬上限及旧型号授权语义。长期资格成立、没有可用临时等级授权时，未来、过期和撤销的临时记录不能阻断按账号额度创建。需要临时授权的账号继续严格检查时间、撤销与范围。

以实际响应核对 `/me/gpu-authorizations` 与准入的同池口径，提供有效授权和两级独立余量的响应样例给 W4。可复用中央 `target/review-r39-coordinator/r39d-cross-pool_test.go`，通过隔离库复测同池累计、跨池独立、直接资格、严格临时授权、释放复用及旧型号授权。在 `services/lab-policy` 运行 `go test ./internal/engine ./internal/store ./internal/httpapi -run 'TestR3[789]|TestGrantExpiryAndRevocationBlockNewBuilds' -count=1`，数据库为临时实例。交产品提交、测试结果与响应样例。

## W4 · 并行修创建页

沿用 `/home/jay1an/coder/worktrees/w4-round6-joint`，以中央 `a513f7d` 为参考，产品起点 `3d62b06`。创建页只使用本池当下有效的授权，未来授权不覆盖当前授权，按本池占用和剩余计算卡数。长期资格且无临时授权时，使用 `/me` 中对应等级的账号余额。型号可用和模板上限继续生效，CPU/RAM 在 Coder 创建时填写。保持单卡现网申请修订与既有入口。

复用中央 `target/review-r39-coordinator/r39d-coordinator-probe.test.tsx`，补长期资格、同池时段切换、剩余 0/1/2、过期授权、别池占用及正确的 Coder `param.gpu_count`。在 `web/lab-portal` 运行 `npx --no-install vitest run src/tests/r38-create.test.tsx src/tests/r38-request.test.tsx` 及新增测试，交测试结果和产品提交。可先做页面，以 W2 实际响应联调收尾。

## W5 · 合流后验收

沿用已有验收工作树，等统筹提供 W2/W4 合流 ref。用隔离数据、实际 Policy API、生产构建门户及 W3 模板验证标准 GPU 申请两张、授权、型号和环境选择、生成同型号双卡请求。复测旧标准工作区占一张时只允许再用一张，释放后恢复两张，高级池的独立余额保持，长期资格无授权记录也能创建，未来授权不改变当前授权。提交报告并注明 ref、命令、结果和失败证据。两卡真实调度及释放由统筹现场验收。

三个任务均不需要生产数据库、真实用户数据或宿主机权限。W3 无新增开发任务。
