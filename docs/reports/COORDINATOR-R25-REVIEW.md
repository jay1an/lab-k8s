# R25验收：配色与基础持久化通过，定向回归仍需收口

2026-11-27。已读原 W2 ef4b70d（产品8ad1723）、W4 3082692（产品904f744）。
本轮没有将已知缺陷产品合入中央或发布，没有数据库迁移/镜像构建/Root/用户工作区操作。

## 已通过

- W4资源汇总/CPU内存卡四项对比度14.64/5.62/14.64/5.62；原资源、磁盘、存储页12项通过。
- 实际查看共享目录 resources.png、disk-narrow.png，白底浅字问题已消除，窄屏可读。
  均为有演示标识的fixture候选，不冒充生产截图。其它三张截图实际存在。
- W4已明确停止/删除工作区/个人盘三种语义，stale保留数值而unavailable不误用残值。
- 中央独立启动用户态回环 PostgreSQL、随机新库执行，原Store单调/隔离和HTTP写入/新handler
  读回两项通过，无skip。试验仅本次新库，finally删除库、终止/wait专用PG并回收其临时目录。

## 尚未通过

W2中央新增4个HTTP子例全失败：ListOwn错误、无效JSON、metadata耗尽5秒ctx、读取器nil。
每例先在同owner/卷写入真实持久观测，再请求正常/me/home；均返回unavailable/null，
应返回stale/used=200及原始观测时间。源码分别被early return或过期ctx挡住。
复现 `scripts/review/r25-regressions/run-policy.py --source <W2树>`，
完整输出在 `target/review-r25/policy-regressions.log`。

W4新增1个可见行为用例失败：计算节点workspace_eligible=false，节点卡未显示不可接收。
为控制节点去重时全局隐藏了false文案。应只对控制节点同义句去重，不改其它节点资格提示。
复现 `scripts/review/r25-regressions/run-portal.py --source <W4树>`，
输出在 `target/review-r25/portal-eligibility.log`。主题已过，不重做配色。

## 发送顺序

仅原W2/W4分别按R25F两份短提示词 **同时修**；无需新worker、W1/W3无任务。
两者交小提交后统筹复验/合流，再给原W5本轮定向验收。W5现在不先跑半成品/旧ref。
线上仍R24G；磁盘首份采集启动计划仍待用户答复，普通“worker完成”不当启停许可。
不碰`.kube/`、未提交W5文件、预算、个人文件或旧路由，不重做NAS/旧矩阵/SHA。
