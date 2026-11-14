# W1：集群资源与逐卡遥测

你接手实验室平台第五轮 W1，实现工作交给你，统筹负责指导和验收。你无需旧聊天。先读 `/home/jay1an/coder/development/docs/coordination/workers/ROUND5.md` 及其中列出的共享材料，再从 `coordination-round5-v1` 使用独立 worktree/分支 `worker/w1-round5`。旧 R4 成果已包含在基线，不从旧 worker 分支继续，不自行新开 worker/子代理。

目标是为中文 Portal 提供真实、可降级的全部节点和逐张 GPU 状态。你的范围仅新增 `services/lab-resources/`、`deploy/lab-resources/` 与 `docs/reports/W1-R5.md`。不要修改已有 Policy、Runtime、Portal、原采集器或 Coder patch。需要调整旧采集器时提交建议及现场验证计划。

## 实现要求

1. 提供独立、仅内部访问的只读服务，`GET /internal/v1/resources/snapshot` 返回新增 OpenAPI 的 `ResourceSnapshot`，与未来公开资源接口的成功 body 相同。HTTP 入口由专用 Bearer 读凭据保护；可匿名的 healthz 只能给存活信息。建议配置 `LAB_RESOURCES_LISTEN`、`LAB_RESOURCES_READ_TOKEN`，地址/标签/超时/新鲜度均可配置。W2 通过私网 HTTP 读取，不向浏览器透出该服务或凭据。
2. 复用 `deploy/coder-pilot/cluster-dashboard/src/{cluster,allocation,telemetry}.go` 的可取逻辑，拆出独立模块，**不通过 build.sh/integrate.py 注入 Coder**。现有数据源为 Kubernetes Node/Pod、Metrics Server，及 `lab-coder-telemetry` 中标签 `app=coder-node-telemetry`、键 `sample` 的 ConfigMap。旧 collector 已采 nvidia-smi 与 PodResources；本轮不强装 DCGM/Prometheus。可引用 NVIDIA 官方资料说明指标，但不把新监控安装作为页面前置。
3. 分配量统计所有 namespace 的已绑定节点、非 Succeeded/Failed Pod；绑定但 Pending 要计入，未绑定 Pending 不能分摊到节点；删除中的非终态仍占用。使用匹配现有 Kubernetes 版本的有效 Pod requests 算法，覆盖 init/可重启 sidecar、overhead、适用的 Pod 级资源及已生效 resize，不能只加普通 containers。不要顺带升级 Kubernetes、provider 或整个工程依赖。分页/超时/无权限不能返回貌似完整的 0 占用。
4. GPU capacity、allocatable、已请求卡数与逐卡实际分配状态分别保留。只有现有 PodResources 遥测能证明具体设备分配；不得拿 GPU 利用率、显存占用、卡序号猜分配。整卡已分配而利用率 0% 的例子必须正确。型号从真实硬件遥测/可信节点标签读取；显存按实际报告单位转换为 bytes，展示单卡，不硬编码 T4=16GiB。映射不到型号/权限标签就 null。权限标签来自受控配置，对权限没有写入作用。
5. 所有节点均可列出，角色、Ready、cordon 和是否符合受控工作区选择规则分别展示；不认识的角色/规则不能默认为可调度。计算汇总仅计算 role=compute；各类容量、已分配和实际使用分列。`remaining=max(allocatable-allocated,0)` 只是按分配统计的余量，不是调度承诺。
6. 按契约记录每节点各来源的 observed_at、fresh_until 和状态。保留缓存的原始观测时间，缺失/过期的当前数值置 null，不能使用 response 生成时间刷新旧数据。Node inventory 失败可返回 503；单项指标失败可返回部分 snapshot，但相关汇总必须 unknown，不能漏掉故障节点再求和。拒绝未来时间、节点重建前样本、重复/不完整/超限输入；防止读到一页就把下一页丢失的设备或 Pod 视作空闲。
7. 输出只保留资源视图，不含用户、Pod/Namespace 名、GPU UUID/序列号、节点 IP、目录、进程、环境变量或任意原始标签。公开节点名是用户要求的集群信息；其他标识用契约定义字段。内部也不要输出不必要的隐私。

## 验证与交付

写有意义的聚合/故障测试，并用 httptest 等真实 HTTP 模拟 Kubernetes/遥测来源调用你的实际服务：正常多节点、混合 GPU 型号及显存、0% 已分配卡、Pod 分页、Pending/终态/删除中、requests 特殊容器、来源单独失败、旧/未来样本、节点重建、设备对应未知。验证输出符合冻结 schema，覆盖没有 GPU 的节点和部分未知的汇总。

交专用 ServiceAccount/最小 RBAC/Deployment/NetworkPolicy 的**离线清单**和配置说明：Node/Pod 与 metrics 只读；遥测 ConfigMap 读权限限对应 namespace，不给 Secret/exec/集群写权限。服务本身不能以特权方式读取宿主 socket。现场 collector 权限、标签或安装调整集中写待验收计划。

先交一个可供 W2 接线的提交，说明 URL、配置和失败语义。最终在统筹提供的共同 ref 上协助复验实际 Lab Resources→Policy→LiveApi；上游模拟要明确标注。root/宿主机/集群写/现网部署一律不执行，不改旧预览。报告 `docs/reports/W1-R5.md`，写提交、实际检查/退出码、未执行项及回滚；完成后把报告路径和提交告诉用户，由统筹读取。
