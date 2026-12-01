# R31L：W5准入短复验通过，准备控制服务更新

2026-12-01。读取W5-R31L原报告与新增QA，保留原内容提交。冻结产品仍为36bef608e64e4b969c5dfc4fbe3f35ec43ea7a59；W5实际回环准入链policy/runtime=0，无skip。统筹另实跑其两个完整Review相邻反例：去公共批准、公共引用/mount可写均拒绝，全部通过。原R31H已通过部分不重复验收。

W5报告关于Longhorn缺独立identity的表述基于本轮实现；现有中央四个Policy子例没有单列删除identity的目标，不把该行文字误算成额外实跑用例。匹配身份正例、身份冲突及缺UID/class、旧NFS空class已有实际证据。

源码候选接受，不再派W1–W5任务。准备三份控制镜像（Policy、Runtime、Portal），使用现有缓存，不下载；不变更数据库/observer/存储或网关。之后必须先更新Policy再Runtime，以免严格消费者先运行时仍读取旧无Home事实答复。

最新只读现场3节点Ready、20PVC，当前运行工作区为0（由当前观测确认，不沿用上轮1份运行基线）。三控制服务仍为R30K Policy/R26 Runtime/R30 Portal，各Ready=1；统筹没有启停用户工作区。

操作准备代码：operator/prepare_control_r31.py、control_import_r31.py、control_release_r31.py。构建及部署预检完成后另记准确包与终端步骤；本条不声称已构建或已上线。源码/QA/操作脚本本地提交，不推main。
