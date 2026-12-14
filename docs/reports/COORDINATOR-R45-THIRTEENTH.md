# R45 第十三次复审

2026-12-14，新加坡时间。**只转发下节给 W3**。W2、W4 已合入中央 850df025，W1、W5 无新增任务。没有部署、写入生产数据库或启用现场采集。

## 转发 W3 · 采集证据不完整时停止上报

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 4844a80e。中央固定的 Policy 与门户是 850df025。无需等待其他人。请在你的工作树运行以下一条命令，先复现，提交后复跑。它会在调用目录解析 HEAD，导出已提交源码，分别报告 collector、results、home、replay、joint 的结果。中央探针位于 /home/jay1an/coder/development/scripts/review/r45/collector_test.go.txt。

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
/home/jay1an/coder/development/scripts/review/r45/verify-collector.sh HEAD
```

现有四组通过，仅 collector 失败。请集中修复三个反例，保留已有正例。

1. ambiguousShort。两个不同 CR 名都匹配 handle 前缀，且声明相同绑定，当前 findVolume 返回列表首项并上报 success。收集所有合格候选，只有唯一可信绑定可选，覆盖倒序。参考现有 controller/home_recurring.go 的选卷逻辑，避免两套匹配规则逐渐分叉。
2. partialContradiction。精确 handle 的 kubernetesStatus 缺 namespace 但 pvName 明确是另一块盘，当前仍上报 success。已提供的字段有矛盾时必须拒绝；补冲突 PVC、PV、命名空间的对照。不要把字段整体缺失与部分字段冲突混为一谈。
3. missingItems。模拟列表响应为 items:null，当前当作空列表，发送 unknown 覆盖已有证据。明确空数组才是可信空列表。缺失、null、读取失败应返回错误且零上报。保留唯一缩名、真实空数组和 HTTP 503 三个对照。

仅改隔离采集器及必要的测试。若复用共享匹配逻辑，验证原控制器无行为回退。不得接入正式循环或更改现场、RBAC、周期、NAS。交 SHA、上述五组结果和 docs/reports/W3-R45.md，区分模拟对象和物理卷证据。无需重做 Policy 或门户。

## 合流和验收依据

- W2 e36b0cd4 已在读取时关联当前 READY Home，核对 PV 和初始化 PVC UID。隔离 PostgreSQL 16 验证仅更换 PVC UID、再换 PV 时立即查询均无旧成功，旧快照拒绝，新盘首次失败不继承旧成功。failed 的 run_id 与 backup_uid 不符时也已拒绝。
- W4 963f7634 区分缺字段、显式 null 和有值。旧接口只有手动成功时不再声称从未成功。中央 850df025 类型检查、备份页面 16 项及独立首次创建 16 项均通过。页面使用隔离 Policy 响应回放，未连接现场。
- 原 W2 契约四项 Python 测试通过，但 no_new_data 样例携带 run_id、unknown 样例使用内部原因，送进 HTTP 均为 400。统筹合流时纠正两份样例和说明，将四份请求逐一经真实测试 handler 和临时数据库校验。中央执行 `python3 -B scripts/review/r45/joint.py 850df025 850df025 850df025` 退出 0。
- W3 4844a80e 新增的是读取对象及上报的隔离采集器。此前已合入的解析、映射与本次接口兼容。新增检查以 fake Kubernetes 和记录器验证是否应发送；joint 单独核对序列化、Policy 及门户，不证明现场 Longhorn、网络或真实调度已验收。

## 减少重复返工

每轮注明原失败复测、新增场景和待现场验证三类结果。给 worker 的命令在调用方解析提交并固定依赖版本，避免中央 HEAD 与工作树 HEAD 混用。测试报告引用命令、提交和观测结果。能在统筹合流时消除的样例与文档偏差直接校正，不要求多方重复提交。新功能开始前先给出正反例和验收边界。
