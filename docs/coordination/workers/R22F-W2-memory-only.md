# 原W2：只对齐双工作区内存输入

继续原工作树/分支，从ae6a31a/1989e30接着做；真实Home/隔离回归接受，不重跑认证/存储全套，不新worker，不现场操作。

原要求A同时运行两个各1CPU/2Gi工作区。你交的A总内存2Gi只够一个；W3也把它固定成2Gi。统一改为：A总预算2000m/**4GiB**/2ws/Home1Gi；B1000m/2GiB/1ws/Home2Gi；两个用户的单workspace测试规格均1000m/2Gi，GPU/scratch仍0。旧用户100Gi和其它额度不改。

仅同步scripts/pilot的JSON、RUNBOOK、preflight及该处必要定向样例，明确每workspace规格和合计，A4Gi正例通过/A2Gi拒绝。无需新业务API/镜像或全套回归。给W3一个小ref及 `docs/reports/W2-R22F.md`，由用户转交。中央 `contracts/R22-NAS-HOME-PILOT.md` 已补准确预算。
