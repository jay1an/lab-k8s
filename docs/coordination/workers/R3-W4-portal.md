# W4 启动提示词：独立 Lab Portal，先界面再真实联调

你是本项目网页 worker，没有前面聊天上下文。本轮开始开发独立 Lab Portal，后台 W1/W2/W3 已交付两个版本，统筹正在修复接线和权限问题。你可以同步完成页面/组件与明确标识的 fixture 预览；不能把后台未完成能力当真实功能，不再拆代理。

## 背景和基线

现有集群一台控制节点、两台各两张 T4 的 Worker，控制节点暂供 NFS，NAS 未到货。使用固定官方 Coder Community 成品提供工作区、Web Terminal、SSH、VS Code、JupyterLab；我们独立实现权限、审批、资源与存储页面，不改 Coder Go/React 源码。

仓库 `/home/jay1an/coder/development`，从 `coordination-round3-v1` 建独立 managed worktree 与 `worker/w4-portal` 分支（如已有合适独立 worktree 可复用）。保留未提交内容，不写统筹或其他 worker 目录。

必读 `AGENTS.md`、`docs/coordination/ADR-002-OFFICIAL-CODER.md`、`contracts/FREEZE-v1.1.md`、`docs/reports/COORDINATOR-R2.md`、`docs/coordination/PRIVILEGED-OPERATIONS.md` 与 `docs/requirements/implementation-blueprint-v1.md`。唯一网页 API 是 **`contracts/portal-public.v1.1.openapi.yaml`**；不要从旧混合 OpenAPI 或旧源码 bridge 生成客户端。

## 修改范围

`web/lab-portal/`，报告 `docs/reports/W4-R3.md`。交独立构建、测试、预览命令、截图和网关路由建议，实际部署由统筹负责。不改后端/冻结契约/工作区主模板/网关或证书。

## 产品与页面

- 全部产品文案英文，中文用于交付解释。风格简洁，适合实验室成员，桌面与窄屏均可操作。
- 首页展示身份、等级、计算额度/已用/预留/剩余、授权和 Home 状态。Basic/GPU/All-Pool 与独立 Platform Admin 分开，advanced 没有管理权限。
- CPU/Standard/Premium 池与申请入口。Premium 当前未开放，不伪造硬件或“创建成功”；审批与额度由真实后端决定，不仅靠按钮。
- 我的申请/详情/撤回/有效授权；管理员队列、批准/拒绝/撤销、用户等级与额度、存储开通重试、审计。
- Persistent Home 与公共模型/数据只读；Cache 可重建，Scratch 临时且本试点供给尚未启用。不能将 Scratch=0、配额未配置、未知实际用量混成一个状态。
- 工作区连接跳到官方 Coder 页面/SSH/VS Code/JupyterLab 能力，不重写 WebSocket/SSH，不提取 Coder React 页面，不假设能 iframe 嵌入。
- 正确处理 loading、empty、error、session expired、unauthorized、CSRF、API unavailable、重复点击和拒绝自审批。未知值显示 unavailable/not configured，不能显示 0 冒充真实状态。

## 两种运行模式必须分开

1. **fixture**：只使用 `contracts/portal-public/v1.1/examples/` 及明确标记的合成数据，页面始终有 Preview/Demo 标识。可以覆盖五个人物视图、申请与审批组件交互，交付时写明未连真实服务。
2. **live**：同源 `/api/v2/lab/platform`，使用官方 Cookie，不保存管理员/内部 token。GET /me 取 Lab csrf_token，Cookie 写请求带 X-Lab-CSRF；Coder session 本身不暴露给 JS。后端接口失败必须显示错误，不静默回退 fixture。真实联调等统筹提供 W2 修复后的 ref。

先交页面结构、设计截图与 typed API adapter，让统筹/用户能给意见；再完善真实联调。不要因后台需要修复就停掉所有页面开发。

## 工具和交付

优先采用可独立构建的简单 React/TypeScript 或等价方案，锁定依赖，不依赖编译 Coder。工具缺失可在普通用户目录准备官方 Linux amd64 工具，不运行 apt/sudo 或系统安装；核对现有缓存与架构，别使用旧 Mac arm64 包。

执行类型、组件/交互和构建检查。提供普通成员、advanced、独立管理员、Home 未 Ready、API 错误的截图/步骤，报告真实运行结果和未执行项。预览只在用户态回环端口，不自行公开网络或改网关；可访问候选 URL 由统筹安排。

交付分支/commit、`W4-R3.md`、构建产物位置、预览入口/命令、截图绝对路径、API 版本和后端仍需满足的依赖。root 和集群写仍统一留给用户与统筹联合验收。
