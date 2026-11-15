# Worker 提示词

**当前派工：[R6E原W2续办](R6E-W2-CONTINUE.md)，仍是同一R6E任务。** [复验报告](../../reports/COORDINATOR-R6E.md)明确多数必测未执行；workspace超时已定位为错接口404，统筹正确路径诊断9+2通过。原W2在现分支继续完整E1–E6，不另开轮次/分支/worker；共同基线coordination-round6-auth-evidence-v1不变。W1/W3/W4不返工、现场边界不变。

| Worker | 本轮完整提示词 |
| --- | --- |
| W1 | 本轮本机验收通过，无需返工 |
| W2 | [R6E续办：修轮询并完成原E1–E6](R6E-W2-CONTINUE.md) |
| W3 | 本轮本机验收通过，无需返工；真实调度/原生连接待现场 |
| W4 | 本轮本机验收通过，无需返工；真实登录/发布待后续 |

**W2原[5位鉴权补充任务](R6F-W2-five-character-auth-evaluation.md)仍是最低要求**。转换参数与全新同UUID会话已经修好并接受，不重做；同人撤销矩阵、未知身份、有效回跳、非空workspace权限等须实际执行。现成工具与合成模板权限已提供。新小提交干净，旧109c866仍不得整体合入。

仅原W2收尾，参数沿用ROUND6-JOINT/R6C；原[R6D](ROUND6-AUTH-FINISH.md)、[R6C](ROUND6-CLOSEOUT.md)、[R6J](ROUND6-JOINT.md)、[R6F](ROUND6-FIXES.md)及下面记录仅为历史，不重发已关闭任务。现场变更由联合步骤处理。

**当前无需重发旧任务。第五轮本机集成已通过**，见 [R5J统筹报告](../../reports/COORDINATOR-R5J.md)，定位 `coordination-round5-integrated-v1`。进入[中文网页联合验收](../PORTAL-PREVIEW.md)：4190为实际API/隔离库、上游资源与Coder模拟。用户与统筹意见先集中[记录](../PORTAL-REVIEW-R5.md)，再给W4一份界面微调；现场root/集群/真实IDE仍待联合验收。以下全部为历史派工，不能自动重跑。

**当前派工：[共同链路补修](ROUND5-JOINT.md)，基线 `coordination-round5-joint-review-v1`。** 四方修订已完成，原24项全过；实际服务联调仍有已复现的资源接缝，见 [R5F报告](../../reports/COORDINATOR-R5F.md)。继续现有 worker，不新开：

| Worker | 当前任务 |
| --- | --- |
| W1 | [来源时间聚合与 CPU 量值](R5J-W1-resource-wire.md) |
| W2 | [错误/数字边界与真实 W1 联调](R5J-W2-real-integration.md) |
| W4 | [共同 LiveApi 与连接服务术语](R5J-W4-live-acceptance.md) |
| W3 | 本机修订通过，暂不返工；原生连接待现场 |

下面为历史派工，不重发旧任务。

**上一阶段派工为 [第五轮验收后修订](ROUND5-FIXES.md)，基线 `coordination-round5-review-v1`。** 四方初稿当时未通过，现已关闭原24场景；4185仍为中文演示。

| Worker | 本轮完整提示词 |
| --- | --- |
| W1 | [修资源统计/完整性/过期](R5F-W1-resources.md) |
| W2 | [修公开边界并完成生产接线](R5F-W2-api-wiring.md) |
| W3 | [修凭据隔离与原生应用语义](R5F-W3-native-access.md) |
| W4 | [修页面失效/重试/分页与中文](R5F-W4-portal-state.md) |

四人可以同时修订，统一接口与文件归属见 ROUND5-FIXES；W2 当前基线已含 W3 包，须完成生产接线，再对共同 ref 跑真实 LiveApi。root/宿主机/集群写仍留到联合验收。[第五轮原任务](ROUND5.md) 保留背景，不能继续按旧基线交未接线初稿。

下面为历史记录。第四轮四方已交付并完成统筹本机集成，见 [R4 验收报告](../../reports/COORDINATOR-R4.md)，定位标签 `coordination-round4-integrated-v1`，不重发旧任务。

**历史 [第四轮任务](ROUND4.md)，当时开发基线为 `coordination-round4-v1`。** 第三轮四方成果、统筹小修与失败证据已包含在该标签中。

| Worker | 第四轮提示词（不重发） |
| --- | --- |
| W1 | [接管后台队列与执行器，打通存储开通](R4-W1-storage-end-to-end.md) |
| W2 | [权限与资源账本证据链](R4-W2-lifecycle.md) |
| W3 | [主模板 gate 与确认释放](R4-W3-template-runtime.md) |
| W4 | [网页表达修订与真实接口](R4-W4-portal-review.md) |

可以同时写代码；用户可先验收已有 [fixture 界面](../PORTAL-PREVIEW.md)。最终联调由统筹先合成 W1/W2 producer 修订，再给 W3/W4 同一 ref；不能以旧基线或演示代替允许创建/停止流程。

worker 使用各自 worktree/分支；干净的旧 worktree 可从新标签切新分支，不覆盖旧成果。root、宿主机管理和集群写全部留到用户与统筹联合验收，见 [执行边界](../PRIVILEGED-OPERATIONS.md)。

[第一轮计划](../PLAN.md)、[第二轮任务](ROUND2.md)、[第三轮任务](ROUND3.md) 和旧提示词保留作历史。其旧职责、源码 bridge/UI overlay、HMAC、旧 Namespace 与旧 ref 不覆盖第四轮协议。
