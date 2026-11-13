# Portal 合成样例

这些文件只用于组件、测试和显式标识的 fixture 预览，不代表真实用户、额度、存储用量或硬件实时状态。

- `me-basic.json`、`me-gpu.json`、`me-advanced.json`：三个成员等级，均不是管理员。
- `me-admin.json`：独立 Platform Admin，计算等级仍为 basic。
- `me-onboarding.json`：个人存储尚未开通。

空用量保持 null；Premium 池未开放；样例中的 csrf 值不是会话或服务凭据。正式模式不得在请求失败后回退到这些样例。

结构目标是 `contracts/portal-public.v1.1.openapi.yaml`。统筹已检查 JSON 语法、引用完整性，以及样例的字段类型、必填、枚举和数值边界。该检查不等于完整 JSON Schema 校验；当前主机没有完整验证库，W2/W4 交付时需在各自测试工具中补 schema 一致性验证。
