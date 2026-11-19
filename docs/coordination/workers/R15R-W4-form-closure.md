# 原W4：混卡校验与硬件展示收口

沿用ec42c47原分支，既有统一PortalApi/环境版本管理保留。类型检查、原GPU表单2项和真实W4 body→W2 handler 201已通过，不重写请求格式或旧认证流程。

1. 中央 `scripts/review/fixtures/r15q-gpu-form.test.tsx.txt` 复现mixed_card_node=true仍可选。选项与提交校验都拒绝混卡/未验证精确selector的目录，错误中文明确；不能只显示一行混卡提示仍发请求。服务端仍是最终权限边界。
2. Request详情/管理员审批/Grant目前主要显示type_id×张数，补目录产品名与可见/标称显存（有值才显示）及整卡数，不能把T4标称16Gi当可见15Gi。Request字段spec.gpu_type_id、Grant字段spec.max_spec.gpu_type_id已对齐，保留。
3. 类型不再在目录或旧记录缺type时保留可解释的ID/“型号未记录/无法确认”，不要猜型号、容量或授予新权限；审批不能改型号。CPU不加GPU行。
4. 用现有Node绝对目录 `/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin` 做目标测试：混卡/unknown/0不可提交、HTTP失败保留输入重试、Request与Grant展示，保持会话切换旧数据清理。沿用PortalApi，不新增token缓存。

交 `docs/reports/W4-R15R.md`，给小commit供W5，不等GPU现场/CUDA。无root/现场/真实账号库/Secret/部署，不新增worker或自动消息。
