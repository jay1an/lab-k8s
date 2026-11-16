# ADR-002：使用官方 Coder 成品，实验室能力独立实现

状态：按用户最新方向采用，替代第一轮“把新策略和页面补丁打入 Coder 源码”的集成路线。集成可行性仍需以固定版本实测；没有因此批准任何现场变更。

2026-11-16身份路线补充：用户在要求继续支持5位新设/重置并完成本机可行性验证后，已明确选择**独立身份服务+官方Coder OIDC，准备隔离候选**，见[已选方案](AUTH-OIDC-CANDIDATE-PROPOSAL.md)及[R7](workers/ROUND7-IDENTITY-CANDIDATE.md)。保持无上游fork路线，不采用日常SQL密码写入；现有Keycloak/真实库/集群/网关与切流仍未授权改动。

依据：`docs/requirements/implementation-blueprint-v1.md` 和用户“最好不要用完整的 Coder 开源项目，只挑选功能”的表述。

## 对需求的准确解释

蓝图第 0 节与 ADR-001 的实际路线是保留官方 Coder Community Server/Agent/CLI，通过官方 Helm、REST API、Terraform 模板与工作区镜像按需使用功能。它没有要求把 Agent、SSH 或 Terminal 的 Go 源码拆成脱离 Coder Server 的独立产品。

本项目据此采用“官方成品作为基础组件、实验室能力独立实现”。不维护完整上游源码 Fork，不在日常交付中重新编译 Coder Go 后端或 React 前端。单独抽出连接协议、重写 Agent 服务端或完全去掉 Coder，属于另一项架构变更，本次不执行。

官方资料核对：

- Kubernetes/Helm 安装：https://coder.com/docs/install/server/kubernetes
- 工作区公开 API：https://coder.com/docs/reference/api/workspaces
- 资源生命周期：https://coder.com/docs/admin/templates/extending-templates/resource-persistence

在线文档当前显示 v2.39；实现必须核对既有固定 v2.38.7 源码/API 和相应官方产物，不能照抄最新示例而顺带升级。

## 组件分工

| 组件 | 本轮方式 |
| --- | --- |
| Coder Server / Agent / CLI | 官方固定版本产物，保留工作区、连接、终端与应用代理 |
| 用户工作区 | 管理员控制的 Terraform 模板和固定 CPU/CUDA 镜像 |
| Lab API | 独立进程，复用 W2 策略、审批、配额、审计模型，通过受验证的 Coder 会话与公开 API 接入 |
| Lab Runtime | 复用 W3 的 Namespace、配额投影、准入和对账，动态判定只读，不在 webhook 扣额度 |
| Lab Storage | 复用 W1 的受保护执行器、硬配额与注册表；独立于工作区生命周期 |
| Lab Portal | 独立网页，提供资源、申请、审批和存储页面；连接/IDE 仍进入 Coder 官方入口 |
| 资源看板 | 复用已有采集器的数据采集能力，独立 API/Portal 展示，不依赖注入 Coder 页面 |

Portal 的首选部署为独立服务，由网关受控路由到同一站点的 `/lab/`；具体路由、Cookie、CSRF、回跳和子域需要先验证。不能假设用户在两个站点各登录一次就等于统一身份。

## 身份与防绕过的前置证明

1. Lab API 验证真实 Coder 会话并取得 UUID，不信任自报用户头、角色、Namespace 或工作区标签。日常平台管理员资格以 Lab 权限记录为准，不自动将全部 Coder owner 等同于 Platform Admin。
2. 服务端通过官方 API/受控模板 helper 建立可信 Workspace/owner/build/spec/Grant 绑定。helper 的凭据和模板来源必须受保护，不能进入用户可见参数、日志或 Workspace。
3. 原生 Coder UI/API/CLI、Start、Update 也必须受最终准入约束。绕过 Portal 不得越权。身份关联暂未完成的受管工作区失败关闭，不能因取消源码 hook 而放弃约束。
4. Web 公共接口不能代理或签名内部执行接口。内部 endpoint、服务身份与权限分别限制，准入、存储、对账各有明确操作范围。
5. 配额以真实资源与预留为准。创建 build 记录不等于 Pod 已运行，停止请求提交不等于 GPU 已释放；需要可重试、可恢复的独立对账机制。

这五点是 W2/W3 下一轮的第一项交付。未证明前不冻结最终接口、不开放 Premium 自助路径，也不将网页原型当完成。

## 保留现网与已有功能

当前定制版继续运行，官方版先准备独立候选环境，数据库恢复到独立持久库后核对账号/工作区 ID；不直接替换现网二进制，也不同时升级 Kubernetes、数据库或 Terraform provider。

用户名登录、免真实邮箱建号、密码策略、Cluster 看板、浏览器应用回跳属于现有定制点。迁回官方产物前必须逐项列出“官方已支持 / Lab API 或 Portal 适配 / 需要明确取舍”，不得静默丢掉用户功能。尽量通过适配层满足；若确需上游变更，单独提供最小变更与依据供统筹评审。

旧 `cluster-dashboard/`、`policy-bridge/` 作为现网恢复与第一轮评审材料保留，不再将其源码 patch 接入新发布流水线。W2 的旧 bridge 已发现权限边界问题，不可部署。

## 已冻结的跨模块命名与状态规则

- 新用户 Namespace：`coder-u-<完整规范 UUID>`，例如 `coder-u-11111111-1111-4111-8111-111111111111`，不得截短。
- Namespace 主归属标签：`lab.example/owner-id=<完整规范 UUID>`；管理标签沿用 W3 的 `lab.example/managed-by=lab-runtime`。旧系统标签仅作显式兼容，不单独决定新归属。
- 个人 PVC：`home-<uuid32>`；公共卷 `datasets`、`models`；旧用户绑定经过独立核验保留，不按新名称重建或认领。
- `NamespaceReady`、`HomeReady`、`WorkspaceReady` 分开。尚无 Home 的新用户仍可创建安全 Namespace 和零计算额度，不能陷入“先有 Home 才建 NS、先有 NS 才建 Home”的循环。
- 计算、GPU、Pod、Scratch 的有效额度为 0 时必须明确投影 0，不能省略后成为不限额；额外 Grant 的有效额度与回收由 W2 计算，W3 投影。
- W2 交付完整内部契约与共享样例；W3、W1 都对同一契约做真实用户态 HTTP/数据库测试，不分别声称自己的草案已冻结。
- Scratch 继续要求数据 SSD、硬限制、拓扑与回收；W1 的静态分配器不等于 W3 Generic Ephemeral Volume 所需的实际供给链。供给链成对验证之前，候选的 Scratch 显式关闭，列为未完成，不回退系统盘。

## 本轮执行边界

root、宿主机管理和集群管理写操作仍留到用户与统筹联合验收。第一轮交付只导入 `integration/review-round1` 作为评审和修订起点，尚未进入主分支或部署。下一轮基线为 `coordination-round2-v1`。
