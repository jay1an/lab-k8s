# 原W5 共享门槛通过后的实际完整流程验收

**前置现已满足。请改发包含最新 ref 和边界的 [R16L W5 完整提示词](R16L-W5-integrated-acceptance.md)。** W2 `76cc61e` 已由统筹独立复跑共同入口全绿，见 [R16K复验](../../reports/COORDINATOR-R16K-REVIEW.md)；不再等待相同接口/报告。下面保留旧任务范围，新提示词包含实际多后端分派和完成/接收时间不同的重点。

1. 从实际API配置两个已统一登记身份的用户、不同容量，真实Client/Runner处理各自task，不改包、不SQL seed SSD Ready。断言执行身份/个人路径正确、后端report后PROVISIONING与双flag、真实Runtime读取fake Kube→完整evidence→双flag/空间READY，配置revision不因观测增加。
2. 真临时文件sync发布→新目录恢复，含manifest.json/空目录；连续任务/失败/重试不因同秒冲突或重放复制而丢文件。任务元数据/最近成功时间服务端持久，失败保旧、工作盘仍可用。自动调度/单任务、实际续租/失租不发布、重启有目标。
3. 实际Controller首次创建时PV/PVC异步、单边创建失败后重试、未绑定到Bound、扩容观测/保Retain与外来对象拒绝也需要验证。当前W3旧负例通过不代表这些生命周期已过；发现具体失败只定位责任方/实际调用，勿重开全员旧矩阵。
4. 真admit/helper/Decide→模板/准入，尤其owner/Ready/UID/claim与本人目录一致。公开DTO与W4现有客户端对齐，真实现网页面及kernel/NFS/跨节点隔离仍统筹联合。fake必须明确，不因共享脚本退出0就判所有功能通过。

交`docs/reports/W5-R16J.md`，具体两方/Runtime ref、全流程实际状态/文件/失败与未执行。随机库finally DROP，不root/SSH/kubectl/真实库/Secret/private/用户目录/下载/新worker/自动消息，不代改产品。
