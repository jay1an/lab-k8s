# R21L：合成试点候选，剩settings单点修订

2026-11-24，新加坡时间。已读W5-R21K与三方报告。接受W1 f26e369 selector/材料、W3 a7b2508、W4 10424fe和W2 3be8d5f已过主链；W2 settings内嵌任务仍未过滤，报告与源码不符，W5失败成立。

不再让其它组件等待：统筹按模块所有权把上述已验来源整合到中央候选，**标记不可发布**，W2最后小提交到后再追加。只取受管目录的新增/修改文件，保留中央独有QA/运维文件和worker未提交测试；未改业务实现。两个文件仅清理来源末尾多余空行。W5未提交报告及.kube均未动。

## 本机整合检查

- 新Policy和Runtime实际命令二进制构建通过；目标包测试代码编译通过（run '^$'，不是重跑功能测试）。
- Portal中央整合源码typecheck通过。
- W1 selector匹配两compute/排除management，13 OCI layout读取images=13/bad=[]。
- 未重跑已通过的认证/GPU/整套W5矩阵；不把编译检查称为功能验收。

## 候选与后续

自有准备目录`/home/jay1an/coder/development/target/prepare-longhorn-r21l/`，含SOURCES.json、构建bin与PLAN.md，状态candidate_not_deployed/public_settings_fix_pending。这是准备材料，没有执行宿主机/集群变更，也不宣称可直接执行安装。

只发原W2的R21L-W2-settings-only；小ref后发W5的R21L-W5-settings-only。W1/W3/W4暂停产品返工。最终W2修复通过后更新候选、构建控制镜像并准备可审阅的节点前置/导入/Longhorn隔离部署命令；root与实际集群步骤仍由用户与统筹联合执行。无额外SHA/旧回退包。
