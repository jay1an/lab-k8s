# 第五轮派工准备

用户指定统筹只负责指导与验收，实现交给 worker；沿用现有 W1–W4，无需新增 worker。用户手动发送各份提示词，本次没有创建或发送 worker 会话。

基线 `coordination-round5-v1` 继承 `coordination-round4-integrated-v1`（`7642ba3`）。本次只新增/更新派工、契约、合成样例与协作说明，**没有修改产品实现、部署集群或替换现有 4182 预览**。英文到中文、新资源看板和连接适配均待 worker 实现。

交付入口：

- `docs/coordination/workers/ROUND5.md` 和四份 `R5-W<n>-*.md`：独立工作范围、同一开发基线、并行接缝、报告与 root 延后要求。
- `contracts/R5-RESOURCES-ACCESS.md`、`portal-resources-access.v1.2.openapi.json`：三条只读扩展，14 个 schema；原 v1.1 契约/类型不变。
- `contracts/portal-resources-access/v1.2/examples/`：3 份明确标记的合成例子，含混合硬件、0% 但已分配的卡、控制节点、未配置 IDE 和官方交接状态，不是当前集群盘点。
- `docs/coordination/ACCEPTANCE-R5.md`：本机和现场验收分别记录。W1/W3 先交 provider，W2 在共同 ref 完成生产接线，W4 对同一 ref 跑实际 LiveApi；统筹不代写实现。

实际检查（均退出 0）：

- `openapi-typescript 7.9.1` 对新增 OpenAPI 成功生成临时类型，外部 v1.1 Error 引用可解析；临时产物不提交。
- Python jsonschema 检查 14 个 schema 以及 3 份 JSON 示例（含 format 校验）通过。
- 样例语义核对通过：计算汇总排除控制节点；剩余向量正确；确有“已分配/0% GPU”；六种连接唯一且 status/access_mode/href/command 一致。
- 原 Portal `npm run check:contract` 通过，v1.1 hash 与生成类型保持原值。
- `git diff --check` 通过。

本轮没有新实现，因此未重复执行整套 R4 产品测试，也没有将示例链接记为真实终端/IDE 连接成功。本轮未取得新的可靠集群实时清单，硬件现状仍仅引用历史交接，后续须由 W1 用获准的只读方式或联合验收确认。

后续：用户分别发送完整提示词或“读取对应绝对路径并执行”的启动指令；worker 完成后统筹直接读取报告/提交、指导修订并独立复验，再与用户验收中文网页。现场 root、集群写、真实数据库迁移和 TLS/网关变更仍待联合验收。
