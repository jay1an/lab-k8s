# R5 修订：沿用四个 worker，关闭统筹实测失败

当前结论：**尚未验收通过**。无需新开 worker。继续现有 W1–W4；统筹只指导、审查、合成与复验，不代写产品修复。先读 `docs/reports/COORDINATOR-R5.md`、`AGENTS.md`、原 ROUND5、root 延后约定和对应 R5F 提示词。

统一起点 **`coordination-round5-review-v1`**，包含四方产品提交（合成点 `1fd6b8a`）、统筹验收证据和本轮修订说明。它是评审标签，不是通过/部署标签。保留自己的旧分支；在合适的干净独立 worktree 切 `worker/w<n>-round5-fixes`，不要在统筹 checkout 或有未提交改动的目录覆盖开发。可以同时开始，不必新建四个聊天。

| Worker | 修订入口 | 文件范围 |
| --- | --- | --- |
| W1 | [资源统计、完整性与 freshness](R5F-W1-resources.md) | 原 `services/lab-resources/`、`deploy/lab-resources/`；报告 `W1-R5F.md` |
| W2 | [真实接线、schema 和统一 URL 白名单](R5F-W2-api-wiring.md) | `services/lab-policy/`，排除 `internal/coderaccess/`；报告 `W2-R5F.md` |
| W3 | [凭据边界、真实应用语义与规范入口](R5F-W3-native-access.md) | `internal/coderaccess/`、原连接设计/必要模板；报告 `W3-R5F.md` |
| W4 | [过期/会话/停止状态失效与交互](R5F-W4-portal-state.md) | `web/lab-portal/`；报告 `W4-R5F.md` |

冻结的 v1.1 与 v1.2 schema 都不改；不重做框架/权限模型，不顺带升级。W2 当前基线已包含 W3 新包，必须完成真正 constructor/config 注入，不再交“等 W3 包存在”的未接线结果。跨目录调整由统筹指导安排；worker 不自行改其他归属文件或发消息给其他任务。

验收探针见 `scripts/review/README.md`，运行 `python3 scripts/review/run-r5-probes.py --section resources|policy|portal`。当前 24 场景均失败；重构辅助代码/构造配置时可改写为正式回归，不能删断言、把拒绝/unknown 改成假成功、或将 fake 默认注入生产。通过自己的原测试不等于这些问题已修。

W2/W3/W4 统一 URL 约束：实际公开主站 URL（含显式允许的端口）、独立受控 wildcard 应用 hostname；主站可能是 `coder.lab.internal` 而应用是 `*.apps.lab.internal`，不能要求应用挂在 `*.coder.lab.internal`，也不能从任意响应 URL 推导信任根。**开发默认命名建议**：W2 `LAB_POLICY_CODER_ACCESS_URL`、`LAB_POLICY_CODER_APP_HOSTNAME`，API 内部地址仍 `LAB_POLICY_CODER_URL`；W4 使用同一部署配置的非敏感公开值（例如 `VITE_CODER_ACCESS_URL`、`VITE_CODER_APP_HOSTNAME`，演示配置单独限定）。W3 constructor 继续 `Config.AccessURL/AppHostname`。W2 负责最后配置接线和对照测试；如需偏离以上建议，先在报告列清理由/映射，不另造互不兼容的默认值。

四方先交修订提交/报告，统筹再合成共同 ref；最终 W2 跑真实 W1 服务+W3 adapter+Policy/隔离 PG 的 HTTP，W4 对同一 ref 的实际 LiveApi 往返。Kube/Coder 可为明确 HTTP 模拟，但三个新公开接口的成功、故障、跨用户与失效场景必须真实经过生产构造器和 handler；不能仅手工注入静态 provider 然后声称已接线。

4185 演示继续可供用户看布局，不代表新 API 或终端实连。沿用回环端口/独立测试库约定，不影响其他服务。root、任何集群写、现网迁移/部署与网关/证书变更全部留到联合验收。报告必须区分本机组件/跨服务与现场，提交可审阅清单和回滚即可。
