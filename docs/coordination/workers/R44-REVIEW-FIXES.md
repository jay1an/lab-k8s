# R44 复审修订 · 校内首个普通成员

中央使用 `integration/review-round6-closeout`。W2 和 W3 的首个 CPU 账号候选是 R44 主线；W1 校外策略和运维可并行。W4 指南已合流并通过类型检查和指南回归。统筹完成复测后发 R44 固定版本给 W5，随后用已确认的独立账号执行现场流程。

## 发给 W2 · 修正首个 CPU 成员开通

沿用 `w2-round6-auth-evidence`，起点 `67d7af1`。复用 `services/lab-policy/internal/httpapi/serve.go` 的认证契约。成员和管理员公共 API 使用 `Coder-Session-Token`，内部 storage/runtime 使用对应角色的 Bearer，来源按已核准服务限定。现网自动注册关闭，给出用现有管理员正常准备 Keycloak 和 Coder 普通 OIDC 成员的操作步骤、明确 UUID 交接和同名冲突检查。工作区配额验证首轮 GPU 与 Scratch 为 0。

真实的未配置个人盘是 HTTP 200、`status=NOT_CONFIGURED`。当前脚本返回 `home_requested=true`，实际未发送 POST；另缺少 `namespace_ready` 门槛。修复状态机，使用 W3 交接的 UUID 与受管 namespace readiness，在未就绪、冲突和失败时给出准确阶段。POST 后区分排队、FAILED 和 READY，确认真实 PVC 才能标记就绪。补测试覆盖认证头、已开通幂等、NOT_CONFIGURED、未就绪、重试和 UUID 错配。交对照的本地命令、提交和报告。轮换脚本可单独交付，R45 统一身份准备见另一份提示词。

## 发给 W3 · 修正首个 CPU 准入与单独的出网站点

沿用 `w3-round6-joint`，起点 `d1f0fa9`。首轮增量改为逐对象字段限定的 JSON Patch，使用 UID 或资源版本以及原字段值保护。变更只追加一个真实验证的 UUID 到 5 个准入选择器和 Runtime 参数。校验确切对象名/namespace、`managed-by` 与 owner 条件。重跑部分成功恢复、同时更新无关字段、过期输入和原四账号保持的测试。回退只恢复本轮字段，当前 README 的整份基线 `kubectl apply` 会干扰并发变更。提交一份可独立验收的首个成员候选，先供统筹合流。

出网候选另交，以中央 `3f4d42b` 的完整工作区 UUID 命名、重复 ID、输出覆盖等防护为基线。`valid-until` 只是注解，目前无清理执行者。提供到期自动撤回的验证，或将候选明确标成由有期限的现场执行器管理。`cleanup_by_uid.py` 的 GET 比较后按名字删除有竞态，DELETE 请求要携带 `DeleteOptions.preconditions.uid`，加同名替换负例。将这些改动与首个 CPU 候选拆开。GPU 到期扩围保留原实卡门槛。

## 发给 W1 · 修正学生 VPN 与备份判据

沿用 `w1-platform-storage`，起点 `21dbc4a`。当前渲染器只接受 `REPLACE_STUDENT_ID`，代入实际测试身份就拒绝；现存通配允许规则也会完整保留。用有效输入生成候选，按实际 Headscale policy 验证学生经所有规则叠加后的权限。用通配、通用成员组和已有授权测试拒绝意外入口，并维持管理员与 `win-test` 的授权。真实策略更新前完成候选校验及明确回退。参考 [ACL 与 grants 的叠加规则](https://tailscale.com/docs/features/access-control/grants/grants-explained)。

NAS 检查将目标可用、最新成功间隔、失败、已核实恢复证据分别输出。补陈旧备份和无效恢复引用负例，超过约定 RPO 时输出对应异常。续期仍按已有回执记录待正式窗口。校内 CPU 试用可独立推进，R45 网关和 NAS 目录准备可并行。
