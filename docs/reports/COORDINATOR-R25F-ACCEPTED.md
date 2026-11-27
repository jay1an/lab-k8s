# R25F修订复测通过，已合流供W5验收

2026-11-27。读取W2 24e6520（产品19f40b0）与W4 e60ddae（产品bbb3c3c）。

## 独立复测

- 真实独立回环PG/新库，无skip：原Store单调/用户卷隔离、HTTP持久化各1项通过；
  之前失败的ListOwn错误、无效JSON、metadata超时、reader=nil四个HTTP子例全过。
  metadata超时子例约5.18秒返回保存的stale值，未丢失原观测时间。
- 计算节点明确不可接收的可见UI回归1/1通过。
- 资源汇总/节点卡四项对比度14.64/5.62/14.64/5.62，通过4.5门槛。
- 本次只复测指定修订，不重复上轮已过的12项UI或截图、不运行历史平台矩阵。

## 合流

中央完整ref **21ba61c**，产品末提交f634c3e。
W2原持久化与修订合为3771376/6a9d8ff；W4原主题与修订合为2b0e950/f634c3e，
各自报告同批合入。无冲突、未覆盖worker未跟踪QA。

现交原W5按 `docs/coordination/workers/R25-W5-integrated-acceptance.md` 验这同一ref，
增加服务/Store重建和整条显示链路检查。W1/W2/W3/W4暂无新任务，不新建worker/自动消息。

## 尚未执行

未部署/构建镜像、未迁移真实数据库、未启停真实工作区、未采集首份真实磁盘用量。
当前线上仍R24G，真实首采集计划仍待用户选择，普通“OK/worker完成”不视为启动许可。
W5通过后统筹准备Policy+Portal联合更新；本轮不用重导Runtime或重编Coder中文资产。
`.kube/`、W5旧未提交文件、预算、个人盘/文件和旧兼容路由保持。

证据：`target/review-r25/policy-regressions.log`、`portal-eligibility.log`。
