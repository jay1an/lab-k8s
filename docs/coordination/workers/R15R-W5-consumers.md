# 原W5：只验新缺口和小提交

继续自有QA分支。R15Q最终追加已读：W1锁定、HTTP时间、Jupyter拼接/合成链与Runtime约束证据接受；不用再重跑旧矩阵。中央新增7个W2消费者失败及1个混卡表单失败，不是需要真实硬件才能测。

1. 先按中央R15Q报告复核 `scripts/review/fixtures/r15q-gpu-consumers_test.go.txt`：同型双卡外部占用、未知混卡、节点离线、过期admit、无Pod预留扣除、旧CPU显存NULL、GPU binding原样重放。自己的随机PG finally DROP；测试seed要有明确新鲜来源，不以修改期望或放宽门禁消绿。
2. W2先交CPU兼容/helper小ref可先验，再验库存修订；冻结约束要用真实admit/重放/Decision/helper，不只查migration存在。外部占用/时间拒绝不得部分写入；已有hold不能误退。
3. W3接helper后补实际字符串→Terraform→PodSpec→Runtime小联合；完整正例能通过，缺/坏/冲突拒绝，CPU/preview兼容。不要只重复手工Constraints目标。
4. W4混卡及展示目标可立即准备，Node不是缺失：把 `/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin` 加PATH。按新小ref跑混卡/unknown/HTTP失败重试/Request与Grant字段，不重做全认证矩阵。
5. W1CPU交接已关闭，CUDA最终产物到了再验普通用户工具/torch/sm_75静态范围；下载进度不算构建完成。官方Coder/Jupyter真实cookie/RBAC和T4设备留统筹，不用自制代理鉴权代替官方证明。

按具体ref分批交 `docs/reports/W5-R15R.md`，不用等全部报告。无root/kubectl（含只读）/真实库/Secret/private/用户Home或验收workspace，无自动消息或新worker。
