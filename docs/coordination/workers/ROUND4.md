# 第四轮：关闭具体失败，与用户并行验收网页

基线仓库 `/home/jay1an/coder/development`，标签 **`coordination-round4-v1`**，包含四方 R3 成果、统筹小修、存储文件拆分、失败探针与补充证据协议。原 worker 分支保留；干净 worktree 可以直接从标签切新功能分支，不重复导入旧提交。

先读 `docs/reports/COORDINATOR-R3.md`、`contracts/R4-EVIDENCE.md`、`contracts/FREEZE-v1.1.md`、`AGENTS.md` 和 `docs/coordination/PRIVILEGED-OPERATIONS.md`。公开网页契约仍用 `contracts/portal-public.v1.1.openapi.yaml`。不再拆代理。

本轮调整职责，避免所有后台缺口都堆给 W2：

| Worker | 任务 | 提示词 |
| --- | --- | --- |
| W1 | 同时修存储后台队列/回执与执行器，完整打通申请到 Ready | [R4-W1](R4-W1-storage-end-to-end.md) |
| W2 | 绑定、Grant、对象证据与资源账本；提供 W3 真正能用的 helper | [R4-W2-lifecycle](R4-W2-lifecycle.md) |
| W3 | 主模板接 gate、可信身份，运行状态与确认释放 | [R4-W3-template-runtime](R4-W3-template-runtime.md) |
| W4 | 网页文案与功能边界修订、真实公开 API 往返 | [R4-W4-portal-review](R4-W4-portal-review.md) |

可以并行写代码，但联调按里程碑推进：W1 先交可通过真实申请→任务→回执的提交；W2 先交带稳定字段的 helper/证据链提交；统筹合成后给 W3/W4 同一集成 ref，再跑完整流程。最终报告必须写清所用精确 ref，不以同一个旧标签、各自 mock 或预期拒绝替代允许/停止流程。

网页 fixture 可立即交用户看布局与文案。现网、root、集群写、官方候选切换仍待用户和统筹联合验收。试点 Scratch 保持禁用，Premium 未开放。
