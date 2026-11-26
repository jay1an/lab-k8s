# R23F复核：主回归已过，尚有原要求未接实

2026-11-26。读W2 `79adea0`（产品9123d6d/af673f4）、W4 `380cb50`
（产品c689eef）报告和源码。原Go3项/页面4项均已通过；**尚未合入或发布W2/W4产品**。
W3已接受的中央源码保持不动，所有用户workspace/预算/磁盘未操作。

## W2仍未完成

- `WorkspaceBuildInfoOwn`只在接口定义、client和测试fake中出现；真实resources.go没有调用，
  仍直接读取LatestBinding。报告的“严格比较当前build、官方版本/outdated”未在handler落实。
- SSE请求先Do再创建3秒子ctx，ctx不绑定请求。新增静默流实测5.001秒才返回，超过承诺上限；
  Home仍100候选串行且无整体期限。Scanner只限单行，未限累计事件。
- 数值仍非指针int64直接解码。直接调用生产homeDiskUsage（无PG）的6个值用例中，
  正常值过；缺used/null used/缺available/used+available>total/超JS安全整数均错误fresh。

## W4仍未完成

主要标题、最近备份时间、manual设置及CPU免审批初始引导通过。
新增3个原状态要求的页面用例全部复现失败：unavailable仍画残留数值条；关闭CPU池仍显示
“无需审批、直接创建”；未知usage/reserved被显示为0。早返回还须保留Home未就绪提醒。
报告明确承认未补未知409与幂等回放专项用例，本轮提示补齐这两个小用例。

## 定向复现与下一步

中央 `scripts/review/r23-regressions/run.py` 用worker源码副本/Go overlay，未改worker文件，
不接真实库/集群，无下载。日志 `target/review-r23/{policy,portal}-regressions.log`。
后端旧3项过、新超时/5数值负例失败；前端4过/3失败。build接线为源码核实，未虚称动态已测。

只给原W2 `R23G-W2-finish-wiring.md`、原W4 `R23G-W4-status-guards.md`，可同时开工；
W2生产DTO小ref后W4最后接线。W1/W3/W5无新任务；不重做已过存储/NAS或历史矩阵，
不创建已知缺陷镜像，不停a1/a2，不读改.kube及W5未提交文件。
