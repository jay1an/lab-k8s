# R5：中文资源看板与原生连接的开发约定

状态：统筹冻结的第五轮**开发输入**，不代表 producer、页面或现场连接已经实现。按用户要求，只指导与验收；实现分给 W1–W4。开发基线 `coordination-round5-v1`，继承已验收 `coordination-round4-integrated-v1`。与历史材料冲突时，本轮“中文 Portal、硬件信息独立于等级标签”的要求优先。

## 契约入口与兼容性

新增 `portal-resources-access.v1.2.openapi.json` 仅描述三条只读扩展；它不取代、改写或复制整份 `portal-public.v1.1.openapi.yaml`。保留后者的 hash、生成类型、Error、Cookie/CSRF 和所有旧路径。扩展自己的 codegen/hash/fixture 检查独立维护。现有 `/meta` 版本不必因可选只读扩展而篡改既有契约。

公开前缀 `/api/v2/lab/platform`，请求为 `GET /resources/snapshot`、`GET /workspaces?limit=20&cursor=...`、`GET /workspaces/{workspace_id}/connections`。全部先核验官方 Coder 会话及 active 账号；资源可由所有有效登录用户读取，工作区和连接只返回本人。GET 不产生新的登录 token、启动/停止工作区或改额度。响应 `Cache-Control: private, no-store`。错误复用 v1.1 Error：未登录 401，无权账号 403；指定工作区不存在/非本人 404；输入错误 400；依赖/配置故障 503 `UNAVAILABLE`，不得暴露内部正文。

W1 内部 `GET /internal/v1/resources/snapshot` 的成功体等同 ResourceSnapshot；仅接受专用读 Bearer，禁止浏览器入口，不接受调用者指定 Kubernetes 地址。healthz 不返回数据或配置。W2 通过部署配置连接，禁止带凭据跨 host 重定向。未配置新依赖时，新接口明确 503，旧 v1.1 路径继续正常。

## 数值、时间与资源来源

- 整数 `cpu_millis`、`memory_bytes`、`gpu_cards`；显存输出 bytes，使用真实 MiB×1024² 换算。所有整数在 JS 安全范围内且非负，非法数据拒绝/unknown，不能溢出或 NaN。资源不是字符串拼单位。显示时中文解释、合理换算。
- `ResourceVector` 表示 cpu_millis/memory_bytes/gpu_cards。Node 的 capacity 是 Kubernetes capacity，allocatable 是其 allocatable；`physical_gpu_count` 独立来自完整硬件遥测，不能把设备插件 capacity 当成已盘点物理卡数。
- allocated 是所有 namespace 中已绑定该节点的非终态 Pod 有效 requests；包括系统和非 Coder 工作负载，含 Pending/删除中，排除未绑定和 Succeeded/Failed。与调度器口径对应的 init/sidecar/overhead/适用的 Pod 级及 resize requests 都要处理；整卡 GPU 按 requests 统计，不以利用率判空闲。Pod 列表必须完整，不能只读一页。
- remaining 按向量逐项 `max(allocatable-allocated,0)`；allocated>allocatable 原值仍保留，不能修成看似正常。它只是按分配统计的余量，不承诺能创建：还受 Ready/cordon/taint/affinity/同节点多卡/个人额度等限制。
- usage 只含 CPU/RAM 实际用量；GPU 实际利用率与显存实际占用在逐卡字段。个人 limits/usage/reserved/effective 仍是 v1.1 策略账本。不能拿节点遥测代替账本或把未调度 reservation 分摊到节点。
- 每个来源状态为 fresh/stale/unavailable/unknown；包含 observed_at、fresh_until，缺失时间为 null。generated_at 是响应组装时间，不是数据观测时间。缓存不能改原时间续期，超过有效期的当前数值必须 null。推荐缓存 15s、原遥测最多 90s，作为配置而非硬编码承诺。
- 200 的 inventory 必须可用且完整（包括分页）；不能取得可靠 inventory 则 503。allocations/metrics/gpu_telemetry 可单独降级。节点与全局均有 sources；某节点一项失效时，该项节点数值为 null，对应 summary 不得只求其余节点之和。完全无 GPU 的已确认节点是 0/空数组；未知 GPU 数据是 null/不完整标记，二者区别。

## ResourceSnapshot

完整字段以 OpenAPI 为准。nodes 包含所有节点；role=compute/control/storage/other，role_note 可解释控制节点临时提供 NFS。workspace_eligible 是是否符合受控模板节点选择条件，不知道规则则 null；Ready 与 cordon 单列，不由 eligible 隐含替代。summary.scope=compute，只汇总 role=compute：node_count、ready_node_count、eligible_node_count、物理 GPU 总数以及 capacity/allocatable/allocated/remaining/usage。eligible_node_count 在选择规则不全时为 null；汇总不是“当前可申请容量”。

每个 GPUDevice 包括节点内设备 index、model、单卡总显存/已用显存、utilization_percent、allocation=allocated/unallocated/unknown、pool_id 与 permission_label。model/显存/权限映射可能为 null。只有完整且新鲜的 PodResources 对应证据才给具体卡 allocated/unallocated；不能根据使用率/显存/顺序猜测，节点已分配卡数仍可由 Pod requests 独立获得。

pool_id 只能 gpu-standard/gpu-premium/null；permission_label 是后台受控映射的中文显示标签，如“标准”“高性能”。它们不代替型号/显存、不是调用者可更改的权限来源。本轮不增加按型号选择硬件的新权限或模板参数。gpu_devices_complete 说明逐卡列表是否完整可信；过期样本不能假装完整。禁止输出 GPU UUID/序列号、其他用户标识、Pod/namespace/IP/进程/路径或任意原始标签。

## Workspaces 与 Connections

列表返回 items 与 next_cursor，默认 limit=20，范围 1–100；cursor 是有界 opaque 字符串，仅作用于本次已核验本人查询。不能由前端提交 owner_id 扩大查询；上游列表带 owner 过滤后仍逐项验证 owner_id。若 Coder 上游按 owner 查询不可靠，宁可返回错误也不能把别人的对象传给前端。空列表只有真实查询完成后才能返回。

WorkspaceSummary 包括 id、owner_id、owner_name、name、status、agent_status、coder_url、observed_at。status=running/starting/stopping/stopped/failed/deleting/deleted/unknown；agent_status=connected/connecting/disconnected/unknown，多 agent 时不得用一个 connected 证明所有应用可用。Coder URL 必须来自核验对象+受控公开主站，不由请求目标拼接。上游内部 API baseURL 与对外 accessURL 分开。

WorkspaceConnections 必须返回六种唯一 kind：terminal、jupyterlab、vscode_web、vscode_desktop、ssh、ports。每项包含 status、access_mode、href、command、reason_code：

| 情形 | status / access_mode | href / command |
| --- | --- | --- |
| 已验证可直接访问的官方网页能力 | ready / direct | 安全 HTTPS 官方目标 / null |
| 官方页面接管连接或 agent 选择 | handoff / coder_handoff | 官方工作区页 / null |
| SSH 命令已可提供 | ready / instruction | null / 不含凭据的正确转义命令 |
| 停止/启动/未配置/不可用 | stopped/starting/not_configured/unavailable / none | null / null |

不以 raw app.url 证明可连接：检查 workspace、agent、应用是否存在、health、share=owner 和固定版本实际路由。reason_code 列表在 schema 中冻结，W4 映射为中文；新增原因先由统筹协调。任何未知/不安全的目标都 fail closed，不能输出 javascript/data/file 或其他任意域 URL。

桌面 VS Code 的原生深链可能涉及官方动态凭据。不能输出 `$SESSION_TOKEN`、Cookie、service token 或带长期凭据的 URI。若固定版本没有经验证的安全公开交接方式，本轮用 `coder_handoff` 并清楚标记，待联合验收核实实际用户步骤；不能把跳转成功当远端已连接。端口预览仍仅 owner，SSH 命令不触发宿主执行。原生 Coder 页可能仍英文，自有 Portal 需全中文。

## W1/W2/W3 的并行接缝

W1 是独立 HTTP producer，不建立跨模块 Go 依赖。W2 自己实现其有界 HTTP client。W3 在 Policy 模块内新建 `internal/coderaccess/` 包，不修改 W2 入口；使用现有依赖/标准库即可完成 HTTP 适配。

W2 的 handler 注入以下**结构接口**，W3 reader 按相同签名实现 WorkspaceAccessReader（不需要 import httpapi）：

```go
type ResourceSnapshotReader interface {
    Snapshot(ctx context.Context) (json.RawMessage, error)
}
type WorkspaceAccessReader interface {
    ListOwn(ctx context.Context, ownerID uuid.UUID, limit int, cursor string) (json.RawMessage, error)
    ConnectionsOwn(ctx context.Context, ownerID, workspaceID uuid.UUID) (json.RawMessage, error)
}
```

这里 RawMessage 只用于降低并行阶段 Go DTO 耦合，**不是允许透传**。W1/W3 输出只准冻结公共 schema 字段；W2 必须解码为显式公共 DTO、验证结构/安全目标，再输出，未知字段或超限/非法 JSON 当依赖故障。输入 ownerID 仅来自经过核验的 identity。非本人/不存在返回既有 `coder.ErrNotFound`；可识别输入错误可用既有 model 验证错误；上游服务凭据失败等其他错误归 503，不能误认当前用户未登录。错误不含 token 或完整上游响应。

W3 自行实现构造函数并尽早在报告中给出参数与校验要求；W2 在共同 ref 中负责生产 constructor/import/config 接线。W2 初期对未注入 provider 返回明确 503，以测试 provider 验证公开接口；生产不能使用 fake。W1/W3 不更改 Policy main.go，W4 不调用新内部端点。

## 来源与验证限制

本地事实入口：`deploy/coder-pilot/workspace/main.tf`、`deploy/coder-pilot/cluster-dashboard/{src,collector}/`、R4 报告、固定 Coder 源码 `target/review-round1/coder/`（只读参考，不能加入新的上游补丁流水线）。历史交接记录不等同本轮实时盘点。

官方参考（在线文档可能高于固定版本，实际实现仍核对 v2.38.7）：

- [Coder Web IDEs](https://coder.com/docs/user-guides/workspace-access/web-ides)：网页 IDE 通过模板应用资源接入，已有模板优先复用。
- [Coder VS Code](https://coder.com/docs/user-guides/workspace-access/vscode)：桌面客户端原生连接与认证交由 Coder 流程。
- [Kubernetes 资源管理](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)：调度 requests 与实际消耗分别展示，细节须按当前集群版本核对。
- [NVIDIA GPU 指标](https://docs.nvidia.com/datacenter/dcgm/latest/reference/dcgm-exporter-metrics.html)：GPU 利用率和显存是不同指标；参考定义不要求本轮安装 DCGM。

示例 `contracts/portal-resources-access/v1.2/examples/` **全部为合成数据**，包含混合硬件以验证 UI，不能导入生产或声称集群拥有该硬件。示例时钟固定，测试应使用可注入时间；不能到真实页面冒充新鲜数据。

最终证据须区分：schema 校验、单元/HTTP 模拟、真实本机跨服务、官方候选/真实集群。Native PTY、Jupyter 内核 WebSocket、桌面 VS Code、SSH 和真实 owner 隔离仍需现场验收，模拟返回 URL 不算这些能力已通过。
