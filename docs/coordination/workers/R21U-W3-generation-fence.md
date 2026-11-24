# 原W3：R21U，隔离旧观测代次并补拒收原因

继续原工作树`/home/jay1an/coder/worktrees/w3-round6-joint`及分支；业务2964291/报告7f55871已验收并发布，不重复R21S。只改services/lab-runtime及自己的报告，不代改W2/门户/部署作用域，不新worker/分支/worktree，不sudo/SSH/真实API/库/Secret/账号，不下载/构建镜像。

## 现场及并行契约

当前三个新服务Ready、HTTPS正常，存储实测已过。但observe每轮accepted 1/2。统筹只读确认：历史workspace 6616466c-be45-453b-ad63-5c2ca1ef83d5的reservation 6c850f34-eddd-4971-be3c-432f9dac0f74已RELEASED、实际所有Pod/controller/job均不存在；Desired仍下发该历史binding，lab-runtime-state还有旧Pod UID。真正运行的3aaf7f16-e95f-4e45-a454-40a120aa249f为COMMITTED，Pod正常。

W2正在并行让Runtime专用Desired列表排除明确终结实例，保留RESERVED/COMMITTED和用户/Home；不增加JSON字段。你现在可开始，不需等W2；收到其小ref后组合验证。中央安全证据：`/home/jay1an/coder/development/target/prepare-home-r21t/checks/{runtime-desired-summary,observation-reservation-readonly,historical-workspace-live-scan}.json`，不读取其它私有文件。

## 仅两项

1. 检查controller.observe对同workspace新build/reservation/spec_revision的处理。目前prev.UID非空时直接拿旧UID/旧reservation上报missing，身份重置只在UID空分支里。确保新的可信Desired代次不能复用上一代UID作为当前缺失/释放证据；完整对象列表为空时才进入当前代次独立的连续空扫描。旧实际Pod/controller/job仍存在、列表不完整或对象不可归属时继续保守阻止错误释放。持久ConfigMap要能从旧版本真实形状恢复，不靠人工清缓存。
2. 保留Rejected/accepted数量不符时不尝试release的既有保护；错误信息附上**有界**的拒收workspace_id/reason，避免只报1/2看不出原因。不得忽略所有inactive拒收、伪造accepted、打印token/请求全文/用户路径。

必要定向回归：旧缓存带UID、旧代已终结但不在Desired时，不再反复上报旧missing；同workspace新build+reservation+revision、无任何对象时，两次完整扫描仅以新代身份走NeverCreatedRelease；当前Pod出现则不释放；不完整列表/不可归属对象不释放；真正活着但预留失效的孤儿Pod仍报告并拒收，不能用W2过滤把危险现场隐藏。只跑受影响测试，不重跑真实Longhorn/认证/GPU或R21S全套。

交小提交和docs/reports/W3-R21U.md，说明与W2 ref的组合结果。旧缓存、账本和API现场由统筹联合验收，不在worker处修改。原W5等两个ref齐再组合验收；Portal/W1/W4不返工。
