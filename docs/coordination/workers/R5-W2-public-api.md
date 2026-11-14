# W2：公开资源与本人工作区接口

你负责第五轮 W2 的实现，统筹只指导和验收。无需旧聊天。先读 `/home/jay1an/coder/development/docs/coordination/workers/ROUND5.md` 及共享材料，从 `coordination-round5-v1` 使用独立 worktree/分支 `worker/w2-round5`。不从旧 R4 worker 分支继续，不自行新开 worker/子代理。

范围为 `services/lab-policy/`，**排除 W3 独占的 `internal/coderaccess/`**；报告为 `docs/reports/W2-R5.md`。本轮 contracts 由统筹冻结，不能改 v1.1、Runtime/Storage 协议或新增只读契约来适配实现。保持 R4 生命周期/账本修复；不要把监控数量写回个人配额或更改准入。

## 公开接口

在既有同源 `/api/v2/lab/platform` 下按 `contracts/portal-resources-access.v1.2.openapi.json` 增加：

- `GET /resources/snapshot`：全部节点及逐卡资源视图。
- `GET /workspaces`：当前用户本人工作区分页列表。
- `GET /workspaces/{workspace_id}/connections`：本人指定工作区的连接能力和安全目标。

`contracts/R5-RESOURCES-ACCESS.md` 定义成功体、故障、字段和 provider 接口。现有 v1.1 的 meta、申请、审批、存储、Cookie/CSRF 行为不变。本轮不增加启动/停止/创建写接口。统一故障复用既有 Error envelope，不把上游正文或凭据放进响应。

## 必须完成

1. 继续用官方 Coder 会话核验 UUID，沿用 cookie/header 冲突、Origin、账号状态与 Lab admin 检查。资源视图允许全部有效登录用户读取；工作区严格本人，管理员也不能借本人接口看其他人的连接。不得接受 URL/body 自报 owner、role、node source URL 等作为授权。
2. W1 仅内部资源服务通过固定配置 `LAB_POLICY_RESOURCES_URL`、`LAB_POLICY_RESOURCES_TOKEN` 调用。设置超时、响应大小/JSON 校验和受控目标，禁止重定向携带凭据。不把该 token、Kubernetes 原文或内部路由带到前端。单项来源故障使用契约的 nullable/status；上游不可用、配置缺失或非法响应返回安全 503，绝不返回演示 snapshot 或空节点成功。
3. 采用共享文档的可注入 `ResourceSnapshotReader`/`WorkspaceAccessReader` 接口。W3 独立编写官方 Coder 适配；你先用测试 provider 完成 handler 和安全边界，**不要在自己的目录重复做第二套 Coder workspace/连接客户端**。W3 同步产出前保留显式未配置 503，不能将 fake 实现装进生产默认值。
4. 工作区列表/连接先经过 verified subject，再交 W3 做 immutable owner 双重核验；其他人的 workspace、被删除或不可见对象返回 404，不能泄露名称。列表分页验证 limit/cursor，不通过不完整列表推断本人没有工作区；断开会话、Coder 故障和空列表区分。响应 Cache-Control/private/no-store，避免跨用户缓存。
5. 对 W1/W3 输出做结构校验和显式公共 DTO 投影；不得把任意 json.RawMessage 或上游对象原封不动转给浏览器。链接仅允许经配置核对的官方主站和应用子域；拒绝 javascript/data/file、userinfo、恶意跳转、未验证外部 app，绝不签发或透出会话 token。桌面 VS Code 的安全官方交接按 W3 证据实现，不能临时拼接带 token 的 URI。
6. 监控只是展示，不修改 GPU pool/Grant/额度语义。相同硬件的标准/高性能标签来自受控映射；不通过改变前端标签放开权限。本轮无需 DB schema 迁移；如发现确需变更，先写具体理由和方案，由统筹指导。

## 并行与接线

先交可独立验证的 handler/provider、W1 HTTP client 和配置提议。W3 在 `internal/coderaccess/` 实现共享接口；统筹给出合成 ref 后，由你在 `cmd/lab-policy/main.go` 完成 W3 constructor/import 与生产配置、W1 client 的真实接线并交补充提交。W3 不修改该命令入口，你不要修改 W3 包。缺他人成果时继续自己的实现和测试，不停在“等接口”；不得将未接线标记为已完成。

测试包含真实 HTTP、既有身份中间件及独立测试 PG/schema：匿名/失效 cookie、身份冲突、Basic/Advanced/Admin 都能看资源、跨用户 404、上游故障/恶意字段/恶意 URL、数据过期与部分 unknown、分页、Cache-Control。回归原有申请/审批/CSRF 与额度测试。

最终用同一集成 ref 的真实 W1 服务（Kube 可 HTTP 模拟）、真实 W3 适配（Coder 可 HTTP 模拟）、真实 Policy/隔离 PG 发起 HTTP；供 W4 的实际 LiveApi 测试接入，不用手写替代公开 API。报告精确 ref、命令、退出码和模拟边界。

遵守 root 延后约定，不 apply、不迁移现网、不改共享预览/数据库/全局代理。部署配置只准备可审阅清单与回滚。交 `docs/reports/W2-R5.md`、提交和配置/接口验证证据，由统筹验收。
