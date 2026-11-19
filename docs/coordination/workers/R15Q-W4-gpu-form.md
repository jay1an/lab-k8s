# 原W4：恢复具体GPU型号申请与审批展示

继续原 `/home/jay1an/coder/worktrees/w4-round6-joint`、原分支，保留已交4b2f595/b22deab统一PortalApi与环境版本管理，不重写这些页面。本轮此前没派你R15P，无需补空报告；现在新增这一项具体工作。

## 最新背景

CPU官方SSH/网页终端/VSCode及Home已由统筹真实通过，用户workspace保留。GPU仍关闭，不等于前端不能开发已到契约。

原“W2无型号申请字段”的等待条件已过时。W2来源 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`：

- 公共GET /api/v2/lab/platform/gpu-types，含type_id/product_name、显存、tier、capacity_known、available/total、whole_card/schedulable/mixed_card_node等。
- POST /requests支持gpu:{type_id,count}，或对应spec.gpu_type_id及gpu_standard/premium数量；Request响应为spec.gpu_type_id，公开Grant响应为spec.max_spec.gpu_type_id，别把两者当相同结构。
- W2将补实际请求/approve/Grant JSON小样例，先按真实handler/结构可开始，不等库存泵/真实GPU上线。

## 实现

1. GPU申请表选择明确型号与整卡数；展示产品名、可见/标称显存（有值才显示）、已知容量和原因。standard/premium只是标签，不替代型号。未知容量不显示0/free，当前无3090/4090/A100就明确不可申请，不静默换T4。
2. 提交一个一致来源的类型/数量字段，别发互相冲突的gpu与spec计数；HTTP错误保留输入，可重试，沿用统一PortalApi/CSRF/401处理，禁止新模块级token缓存。
3. 本人申请详情、管理员审批列表/详情、Grant显示具体型号/显存/整卡数；审批不能改成另一型号。目录字段缺失/旧记录无类型时中文“型号未记录/无法确认”，不猜。
4. CPU无GPU行，CPU普通创建无需审批的既有行为保持；不提供前端越过真实capacity/grant/budget的启动开关，不把申请201当占卡。
5. 目标测试实际请求body、Request的spec.gpu_type_id与Grant的spec.max_spec.gpu_type_id显示、unknown/0/mixed目录、错型号错误保留、管理员/成员差异和账号切换。按W2小样例校准即可，不重跑旧认证全矩阵。

交 `docs/reports/W4-R15Q.md`，写实际commit及未联调/未上线，不声称GPU可用。只改前端/相应测试与报告，无root/kubectl/真实账号库/Secret/现场写，不新worker或自动消息。旧环境管理增量统筹会连同提交链审查，不要丢失。
