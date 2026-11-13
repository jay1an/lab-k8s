# 发给 W4：独立 Lab Portal，复用官方 Coder 连接

你负责实验室平台网页。用户最新蓝图确定使用官方 Coder 成品，Lab API/权限/Portal 独立实现，不 Fork 或重新编译 Coder 前后端。你没有此前上下文，以下文件足以开始。不要再拆代理。

## 背景与基线

现网一台控制节点、两台各两张 T4 的 Worker，控制节点暂供 NFS，NAS 未到货。Coder 已有工作区、SSH、Web Terminal、VS Code、JupyterLab 与预览。新网页负责等级/额度、资源申请、管理员审批、存储与资源状态；终端与 IDE 继续使用 Coder 官方页面/连接，不重写协议和连接组件。

仓库 `/home/jay1an/coder/development`。初始修订 ref `coordination-round2-v1` 不是已冻结 API 版本；开始真实对接前使用统筹随后提供的接口冻结 ref。用独立 worktree 和 `worker/w4-portal` 分支，不改统筹目录或其他 worker 文件。

先读 `AGENTS.md`、`docs/coordination/ADR-002-OFFICIAL-CODER.md`、`CONTRACT.md`、`PRIVILEGED-OPERATIONS.md`、`ACCEPTANCE.md`、`docs/reports/COORDINATOR-R1.md`、`docs/requirements/implementation-blueprint-v1.md`、两份原需求。旧 `W4-coder-ui.md` 的源码 overlay 路线已作废。

## 范围与产品要求

修改 `web/lab-portal/`，报告 `docs/reports/W4-R2.md`；可交静态构建/运行配置与网关路由建议，实际部署由统筹负责。建议独立网页挂 `/lab/`，仍需验证同源路由、静态资源、登录和回跳，不能自己改网关或依赖改 Coder router。

1. 使用英文 UI。用户等级 Basic/GPU/All-Pool Member 与独立 Platform Admin 分开。CPU/Standard/Premium 三类资格，T4 是 Standard，Premium 未开放应清楚显示。
2. 用户首页展示额度、占用、预留、剩余、授权有效期与 Home 状态；数据未知不写 0，不把实时利用率当额度。资源看板读取独立 Lab API，不依赖注入式 Cluster 页面。
3. 提供申请/撤回/详情/授权与关联工作区；管理员提供审批、用户等级/额度、存储开通重试与审计。权限由真实 API 决定，advanced 不获得管理员能力。
4. 接入已有 Coder 身份，不自建第二套密码库、不在浏览器保存内部/管理员凭据。采用 W2 提供的经验证登录/回跳方式，后端始终验证会话与对象所有权。
5. 创建/启停/删除与连接优先使用 W2 的受控 API 或真实官方 Coder 链接。到终端/SSH/VS Code/JupyterLab 使用官方能力，不提取 Coder React 页面，也不重写 WebSocket/SSH 协议。
6. Home/Cache/Scratch 生命周期说明准确。Home 未 Ready 显示开通状态；Scratch 供给未完成时明确不可用，不能用假成功或本地目录冒充 SSD 能力。
7. 完整 loading/empty/error/session-expired/权限拒绝/重复点击；桌面与窄屏可操作，保留已有 Coder 入口。

## 接口与交付

`contracts/lab-platform.openapi.yaml` 第一轮版本尚未统筹冻结。可以先交独立页面设计和明确标注 fixture 的组件；真实联调必须等 W2 v1.1 公共 API 冻结，不能围绕旧源码桥接的角色/状态自行编 API。

锁定所选前端依赖与构建版本，优先简单可维护方案，生成独立静态产物。执行类型、组件、构建与实际浏览器流程验证，截图与测试步骤记录在报告。mock、真实后端、真实集群验证分别标明。

不执行 sudo、系统安装、集群写、网关/证书变更或现网发布。交付分支/commit、报告、页面入口、API 版本、真实与未执行验证，以及给统筹的部署/回滚建议。
