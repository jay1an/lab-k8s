# 接口契约

| 用途 | 入口 |
| --- | --- |
| 门户公开接口、资源和连接 | [公开接口](portal-public.v1.3.openapi.yaml) · [资源与连接](portal-resources-access.v1.2.openapi.json) |
| 独立 GPU 任务 | [训练硬件、驱动观测与调度](training-hardware.md) |
| 平台内部请求与响应 | [内部接口](lab-platform.v1.1.openapi.yaml) · [语义约定](lab-platform.v1.1-semantics.md) |
| 工作区观测、存储回执 | [Runtime](runtime-evidence.v1.1.schema.json) · [Storage](storage-wire.v1.1.schema.json) |

这些固定版本只覆盖约定的字段和路由。查后续扩展时对照 [Policy 路由](../services/lab-policy/internal/httpapi/serve.go)、[门户客户端](../web/lab-portal/src/api/)和 [Runtime 接收端](../services/lab-runtime/internal/policy/)。从[本地验证](../scripts/review/README.md)运行契约与跨组件测试。

v1.3 增加独立训练的按次授权、实际调度时间和学生训练额度。保留 [v1.1 冻结版](portal-public.v1.1.openapi.yaml) 供旧版核对。

## 历史冻结记录

最新结果：[R5J本机集成验收通过](../docs/reports/COORDINATOR-R5J.md)，定位 `coordination-round5-integrated-v1`。v1.1与v1.2冻结schema未改变，实际Resources/Policy/PG/LiveApi在模拟Kube/Coder上游下通过成功/拒绝/来源故障路径；不等同真实官方Coder/集群/IDE或NAS验收。当前进入用户网页反馈，以下阶段说明作为历史保留。

第五轮增加[资源/本人工作区/连接只读开发约定](R5-RESOURCES-ACCESS.md)与 `portal-resources-access.v1.2.openapi.json`，v1.1 原接口不变。四方初稿已合成但[统筹验收未通过](../docs/reports/COORDINATOR-R5.md)，按 `coordination-round5-review-v1` 修订；不能因 schema/各自 mock 已过就宣称真正接线与现场连接可用。

第四轮合成定位为 `coordination-round4-integrated-v1`，统一规则见 [FREEZE-v1.1](FREEZE-v1.1.md) 与 [R4 证据补充](R4-EVIDENCE.md)。公开 Portal v1.1 不变；本机跨服务主流程通过，正式 Coder/集群/硬配额仍未现场验收，不能据此直接发布。

| 文件 | 用途 |
| --- | --- |
| `FREEZE-v1.1.md` | 本轮统筹冻结的鉴权、存储任务与生命周期语义，冲突时优先 |
| `R4-EVIDENCE.md` | 实例、租约证据字段与本轮明确文件归属 |
| `runtime-evidence.v1.1.schema.json`、`storage-wire.v1.1.schema.json` | W1/W2/W3 修订时统一使用的机器可读字段，不代表当前代码已实现 |
| `portal-public.v1.1.openapi.yaml` | 网页唯一公开 API：18 路径、32 schema；正确的官方 Cookie、CSRF 与 null 语义 |
| `portal-public/v1.1/examples/` | 五套合成 `/me` 数据，仅用于显式标识的网页预览 |
| `lab-platform.v1.1.openapi.yaml` | W2 R2 混合候选；内部 schema 由 W2 按冻结规则修订，网页不得直接消费 |
| `lab-platform.v1.1-semantics.md`、`v1.1/samples/` | W2 R2 内部语义/样例，存在实现差异，须与 FREEZE 对齐 |
| `../docs/reports/COORDINATOR-R4.md` | 最新集成证据与现场限制 |

公共接口为同源 `/api/v2/lab/platform/**`，使用经官方 Coder 核验的会话与 Cookie 写入防护。内部 `/internal/v1/**` 在独立监听上按 `runtime|storage|provisioner` 角色校验 Bearer，不能从浏览器调用。停止使用旧 HMAC、源码 bridge 和单用户 snapshot 协议。

v1.0 及旧混合公共 schema 保留作历史材料，不再是网页或部署依据。旧派工见 [第四轮](../docs/coordination/workers/ROUND4.md)，当前进入网页验收与候选准备。
