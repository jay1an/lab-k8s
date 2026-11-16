# 原W1：补真实库/存储产物与四个输入反例

沿用当前worker/w1-round8，读中央ROUND8-JOINT与COORDINATOR-R8F。
合法storageConfig已能被现有工具消费，不重做比较器或旧runtime pack。

1. 修render_candidate边界：registry_status仍AWAITING时即使填了数字也不能executable；
   canonical路径拒绝`..`/符号路径歧义；数据库名/role/psql变量名严格校验或安全引用；
   冲突检查覆盖**数据库PV/路径和Home PV/路径**，不能只检查Home。调用现有storage
   validator核对最终输出。执行样例是合成示范，不得作为实际身份/文件系统已核验的证据。
2. 按共同布局交**实际PG18.6 StatefulSet/Service/Retain PV/PVC/Secret引用**和三库/角色
   初始化/恢复步骤，明确目录/所有者/容量/临时WAL空间/CA。所有写入口默认只计划，
   缺真实输入阻断。不要仅再输出一个databases描述或未校验DDL字符串。
3. 一次计划实际导出portal-storage、lab-storage executor、accept-nfs所需文件及每用户
   PV/PVC；W2 UUID输入到W1的转换可运行，未知UID可审查但不可执行。acceptance中的
   每个输入有产生步骤，不写`prepare ...`，不引用未生成的/etc文件冒充完整交付。
4. 交核心镜像/Portal最终构建上下文和准确最后构建/导入材料。能用户态构建就做；没有
   条件不能编造digest。相关Go源码hash未变可复用；最后等统筹最终ref再冻结发布包。

运行中央`r8f-readiness-probes.py`的W1反例并补成功/失败对照；不要削弱拒绝判据。
交W1-R8J.md、真实输出对象清单/命令和与W2/W3消费关系，仍不做root/现场/旧库操作。
