# 接口契约

[门户接口索引](portal-apis.json)指定每个模块的 OpenAPI 文档和网页类型文件。门户、Policy 测试共用这个入口。生产版本见[当前状态](../docs/STATUS.md)。

| 修改内容 | 开发入口 |
| --- | --- |
| 本人权限、申请审批、管理员和个人盘 | [公开接口 v1.3](portal-public.v1.3.openapi.yaml) |
| 节点、显卡、本人工作区和连接 | [资源与连接 v1.3](portal-resources-access.v1.3.openapi.json) |
| 官方环境、镜像申请和个人镜像 | [环境目录](R15-ENVIRONMENTS.openapi.yaml) · [个人镜像](r57/PERSONAL-IMAGES.openapi.yaml) |
| 独立训练 | [任务接口](portal-training.v1.openapi.yaml) · [环境与调度](training-hardware.md) |
| 建号、资源模板、调权与毕业 | [成员接口](portal-members.v1.openapi.yaml) · [可选权限](../services/lab-policy/internal/model/student_access.json) |
| GPU 集群实况、历史趋势、全员月报、个人明细与模拟追加 | [管理员和个人接口](portal-credits.v1.openapi.yaml) · [统计口径](../docs/design/GPU-CREDITS.md) |
| 备份、SSD、实验盘、工作区用量与可用显卡 | [存储和观测](portal-storage.v1.openapi.yaml) |

## 修改一条接口

1. 对照 [Policy 入口](../services/lab-policy/internal/httpapi/serve.go)和 [API 客户端](../web/lab-portal/src/api/)。区分请求中必须填写的字段、返回时省略的空值和未观测到的用量。账号写入时必填导师列表，空数组表示清空。读取时空列表可以省略。
2. 改同一份文档。若索引中有 `pin`，需一并评审兼容性和更新文档的 SHA-256。进入 `web/lab-portal` 执行 `npm run codegen`。也可按模块执行 `npm run codegen -- members`。提交文档和生成的类型，业务逻辑放在相应的 `.ts` 中。
3. 回到仓库根目录执行 `python3 -IBu scripts/review/check.py --only policy portal http`。Policy 使用实际公开注册表比对请求方法、路径和占位符，镜像管理的有限操作按枚举展开。网页校验生成结果，HTTP 测试用隔离数据库及本地服务逐项校验选中的真实响应。涉及身份和毕业还要执行 [accounts 检查](../scripts/review/README.md)。

路由比对覆盖公开注册表，不能证明每一类响应和错误都已实际发生。新增行为要在[跨服务验证](../scripts/review/local/extensions.py)或对应业务测试中补上成功、拒绝和重试案例。能力开关仍以运行中的服务为准。

## 内部服务

内部接口使用独立监听和服务身份。旧版[内部接口](lab-platform.v1.1.openapi.yaml)及[约定](lab-platform.v1.1-semantics.md)供追溯。修改前核对 [Policy](../services/lab-policy/internal/httpapi/)、[Runtime](../services/lab-runtime/internal/policy/)、[工作区观测](runtime-evidence.v1.1.schema.json)和[存储回执](storage-wire.v1.1.schema.json)。

## 历史版本

[公开 v1.1](portal-public.v1.1.openapi.yaml)、[资源 v1.2](portal-resources-access.v1.2.openapi.json)、[R4 冻结记录](FREEZE-v1.1.md)、[R5 验收](../docs/reports/COORDINATOR-R5J.md)保留用于核对早期版本。公开 v1.3 记录按次训练授权和 Longhorn 个人盘，资源 v1.3 补充工作区模板、规格、额外显卡和驱动信息。

公开 v1.3.2 保留普通撤销的请求格式。当独立训练正使用授权时，请刷新列表，核对任务后同时发送 `stop_running=true` 和匹配 `active_training_id` 的 `training_id`。任务发生变化时返回 `409 CONFLICT`，需要重新确认。运行中的工作区保持原样。

公开 v1.3.3 使用 `PATCH /admin/users/{coder_user_id}/settings` 修改成员设置。旧页面向详情地址提交会收到 `409`。回滚期间若设置地址不可用，请刷新页面，禁止自动向旧地址重发。先从单人详情取得 `settings_revision`，保存时填写 `expected_revision`、`reason` 和要改的字段。`limits` 按字段合并，未提交的额度保持原值。返回 `409` 且 `details.reason` 是 `settings_changed` 或 `settings_revision_required` 时需重新读取并核对，不可自动套用旧草稿。用量刷新不影响保存。响应丢失后原样重发时沿用同一个 `Idempotency-Key`。
