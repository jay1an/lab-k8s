# 本轮接口入口

当前开发基线为 `coordination-round3-v1`，统一规则见 [FREEZE-v1.1](FREEZE-v1.1.md)。第二轮已有实现尚有权限与接线阻断项；冻结目标不表示通过发布验收。

| 文件 | 用途 |
| --- | --- |
| `FREEZE-v1.1.md` | 本轮统筹冻结的鉴权、存储任务与生命周期语义，冲突时优先 |
| `portal-public.v1.1.openapi.yaml` | 网页唯一公开 API：18 路径、32 schema；正确的官方 Cookie、CSRF 与 null 语义 |
| `portal-public/v1.1/examples/` | 五套合成 `/me` 数据，仅用于显式标识的网页预览 |
| `lab-platform.v1.1.openapi.yaml` | W2 R2 混合候选；内部 schema 由 W2 按冻结规则修订，网页不得直接消费 |
| `lab-platform.v1.1-semantics.md`、`v1.1/samples/` | W2 R2 内部语义/样例，存在实现差异，须与 FREEZE 对齐 |
| `../docs/reports/COORDINATOR-R2.md` | 真实失败证据与本轮修订范围 |

公共接口为同源 `/api/v2/lab/platform/**`，使用经官方 Coder 核验的会话与 Cookie 写入防护。内部 `/internal/v1/**` 在独立监听上按 `runtime|storage|provisioner` 角色校验 Bearer，不能从浏览器调用。停止使用旧 HMAC、源码 bridge 和单用户 snapshot 协议。

v1.0 及旧混合公共 schema 保留作历史材料，不再是网页或部署依据。开发任务见 [第三轮](../docs/coordination/workers/ROUND3.md)。
