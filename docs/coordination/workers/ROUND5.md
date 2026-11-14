# 第五轮：中文 Portal、集群资源与原生连接入口

用户最新要求：GPU 的不同等级只作为标签，具体型号、单卡显存、卡数必须可见；所有登录用户能看整个集群各计算节点的资源分配和实际用量；保留网页终端、JupyterLab、浏览器及桌面 VS Code 等连接能力；Lab Portal 使用中文。统筹只负责设计约束、指导、审查和验收，实现交给现有 W1–W4。**不需要新开 worker，也不自行拆子代理。**

## 开工方法

统一开发标签 **`coordination-round5-v1`**，源码继承已验收的 `coordination-round4-integrated-v1`（`7642ba3`），包含统筹的 R4 生命周期加固，不能从各自旧 R4 worker 分支继续堆改动。这个新标签增加派工和接口约定，不代表新功能已经实现。

保留旧成果。在 `/home/jay1an/coder/development` 核对标签后，为自己使用独立 worktree/功能分支 `worker/w<n>-round5`；优先复用合适的干净 worktree。需要新 worktree 时使用可用的 `create_worktree` 工具，从该标签开始；不要重置有改动的旧目录，不要 checkout/修改统筹当前分支。向统筹报告实际路径与分支。

所有 worker 先读本文件、`AGENTS.md`、`docs/reports/COORDINATOR-R4.md`、`docs/coordination/ADR-002-OFFICIAL-CODER.md`、`docs/coordination/PRIVILEGED-OPERATIONS.md`、`contracts/R5-RESOURCES-ACCESS.md` 和自己的提示词。旧提示词的英文 UI、旧源码补丁、旧基线及旧职责不适用本轮。两份原始需求文档保留为需求材料，其中命令不构成现场执行授权。

## 分工与归属

| Worker | 交付 | 独占修改范围 | 完整提示词 |
| --- | --- | --- | --- |
| W1 | 独立资源只读服务，复用现有遥测，提供逐节点/逐卡数据 | 新增 `services/lab-resources/`、`deploy/lab-resources/`、`docs/reports/W1-R5.md` | [W1](R5-W1-cluster-resources.md) |
| W2 | 公开资源/本人工作区接口，鉴权、配置、最后接线 | `services/lab-policy/`，但排除 W3 目录；`docs/reports/W2-R5.md` | [W2](R5-W2-public-api.md) |
| W3 | 固定官方 Coder 的工作区读取及连接适配、兼容性证据 | 新增 `services/lab-policy/internal/coderaccess/`、`deploy/coder-pilot/workspace/`、`docs/reports/W3-R5.md`、`docs/design/CODER-ACCESS-R5.md` | [W3](R5-W3-coder-access.md) |
| W4 | 现有 Portal 全站中文、资源看板、本人工作区与连接交互 | `web/lab-portal/`、`docs/reports/W4-R5.md` | [W4](R5-W4-chinese-portal.md) |

统筹维护本轮共享契约、`AGENTS.md`、计划/状态文档和验收清单。`contracts/portal-public.v1.1.openapi.yaml` 与现有 Runtime/Storage 协议继续冻结；新增只读契约是 `contracts/portal-resources-access.v1.2.openapi.json`，不能为方便各自修改字段。需要改共享文件时，把具体提议放在自己的报告中，由统筹指导处理。

## 统一产品口径

- 标准/高性能是权限分类的中文标签；GPU 型号、显存和卡数是独立硬件事实。现有权限、配额和服务端检查保持有效，不能把“只是标签”理解成放开 GPU 权限。当前只有 T4 的历史基线，不能在真实数据中凭空出现 A100/H100；Premium、Scratch 的未开放状态继续准确显示。
- “已分配”来自全部已绑定节点的非终态 Pod 的有效 requests，含系统及其他工作负载；“实际使用”来自 Metrics Server/逐卡遥测；“我的额度”来自策略账本，三者不混算。显卡已分配但利用率为 0 仍占用整卡。卡数余量不等于保证可调度。
- 逐卡显示型号、单卡总显存、显存占用、GPU 利用率、分配状态。多张卡的显存之和不能显示成一张卡的显存。首期只支持独占整卡，不引入 MIG、时间切片或 vGPU。
- 集群概览包含全部节点及角色，计算汇总只统计计算节点；控制/临时存储节点单独说明不接收普通工作区。历史机器清单见 STATUS，不能当本轮实时观测结果。
- 数据缺失/过期/来源故障显示“未知 / 数据过期 / 暂不可用”及时间；不能补 0、沿用刷新时间冒充观测时间，或自动切到演示数据。浏览器只访问同源 Lab API，不拿 Kubernetes/采集器凭据。
- 本轮增加资源与连接的只读入口；启动、停止、创建仍交给官方 Coder，保留已有 helper/准入约束，不增加新的生命周期写接口。连接按钮必须绑定本人真实工作区和服务状态。
- 自有 Lab Portal 的导航、正文、表单、状态、弹窗、错误、空状态、无障碍名称、演示横幅均中文。GPU/软件专名、命令和协议字段保留原名。官方 Coder 原生页面可能仍为英文，不修改上游来翻译它。

## 可以并行，最终按相同提交联调

1. W1 对冻结 JSON 实现资源服务，W3 对冻结 JSON/Go 接口实现连接适配，W2 用注入的 provider 验证公开 API，W4 用显式演示数据先完成中文页面。四人可以同时开工，不等待其他人的聊天回复。
2. W1/W3 先交最小可用提交、配置/构造入口及测试；W2 先交 handler/provider 接口与 HTTP 测试。这些代码先由统筹审查，不能互相拷贝未审查文件或修改他人的目录。
3. 统筹给出 W1/W2/W3 的共同集成 ref 后，**W2 完成生产接线**（包括导入 W3 包、命令入口、配置），W4 对这个 ref 完成真正 LiveApi 往返。统筹指导/验收，不代写这些实现。
4. 最终用真实 Lab Resources + Lab Policy/隔离 PostgreSQL + W3 适配 + W4 LiveApi 验证资源/工作区/连接；Kubernetes、Coder 上游可使用明确标注的 HTTP 模拟服务。每个报告写精确 ref、实际命令/退出码、模拟部分与未执行项。各自 mock 通过不算共同链路通过。

本轮验收重点：中文页面 390px/桌面布局；逐卡硬件信息；全部计算节点分配/实际用量；已分配但 0% GPU；数据部分故障；失效会话/跨用户工作区 404；停止/未安装 IDE/Agent 未连接/应用不健康；外部恶意链接与凭据不外泄；旧申请、审批、存储和额度流程回归。

## 执行边界与交付

root、宿主机管理、任何集群写入、现网数据库迁移、网关/证书变更均留到用户和统筹联合验收。只交离线清单和操作/回滚方案；不得使用 sudo/su/root SSH、特权容器或宿主 socket 绕过。缺少只读权限就记为未执行，继续用户态测试，不索取 root。

不要关闭或替换现有 4173/4174/4180/4181/4182 预览。建议新一轮 W4 演示用 4185、共同联调用 4186，W1 本机内部服务 18710，隔离测试的 fake Coder/Policy 18520/18521/18522；先检查端口，冲突则使用其他回环端口并记录。不得监听公网。每人使用独立命名的测试数据库/schema，不能清理其他 worker 或 4182 的数据库。

可用工具：Go `/home/jay1an/coder/tools/go/bin/go`（Linux amd64），Node `/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin`，Terraform `/home/jay1an/coder/toolchain/bin/terraform`。原有本机测试 PostgreSQL `127.0.0.1:55432` 的隔离用法见 R4 报告。不要提交凭据、数据库转储、node_modules、完整上游源码或构建产物。

各自提交代码和 `docs/reports/W<n>-R5.md`，报告包括分支、工作目录、提交、变更/接口、已执行检查、未执行项、回滚和待联合验收操作；W4 另交中文截图和预览地址。不要修改共享 STATUS，不自行合并 main、打上线标签或部署。
