# 给W1：只修真实保全漏检与PV引用

基线`coordination-round6-closeout-v1`，先读ROUND6-CLOSEOUT与COORDINATOR-R6J。
原工作树干净后建`worker/w1-round6-closeout`，保留旧分支和产物，范围不变。
三provider包、官方Coder原始产物、helper及主体完整性检查已通过，不重做它们。

1. PVC.volumeName仍为`lab-runtime-pack`，但PV.metadata.name是`lab-platform-runtime`。
   修为同一个现有PV名字，保持PVC/claimRef的`lab-coder-official/lab-platform-runtime`不变。
   用合成后的W3 `check-scheduling.sh`真实读回检查，operator准备的本地路径与YAML一致。
   不改W3/toleration/节点，不apply。
2. 统筹已用官方v2.38.7真实初始化schema+API建合成账号+真实dump/restore复现：
   - 两个空库都缺表，compare_fingerprints仍ok=true；
   - users.hashed_password变了但漏检，因为列未登记；
   - files.data变了但漏检，因为你写的是不存在的content并静默跳过；
   - 正常恢复和用户status正对照能检测，不是psql环境故障。
   修比较器，缺任何必需表/列即失败。使用实际schema的完整规范行/强摘要或等价无漏项方式，
   包含ID/owner/template/build/文件内容/密码hash/关键状态，保留NULL与字段关联，不静默跳过列。
   不能用自己发明六张简化表的成功代替固定官方schema。
3. 默认--execute路径仍只counts。把操作者真正执行的恢复成功门槛接到完整核验，或明确独立步骤
   在操作包中是强制门槛且不将counts标成恢复验收通过。错误仅输出定位/摘要，不输出hash或行值。
4. 在新的随机库用固定官方Coder初始化，真实pg_dump恢复；相同数据通过；同数量换ID/owner/
   template/build/password hash/文件data及缺表缺列均拒绝。结束finally只清自己创建的库。
   复现脚本`/home/jay1an/coder/development/scripts/review/r6j-database-probes.py`。
   PG16工具与LD_LIBRARY_PATH沿用既有测试设置，真实PG18.6不动。
5. R6J产物的Policy仍来自7ebe39a，最新角色token修复在共同ref内；收尾后从精确共同源码重建
   Lab二进制与新的不可变包，更新source_ref/SHA/工具版本。不要覆盖target-r6j旧包，也不要将
   未验证镜像digest写成完成。旧README的参数/路径与实际入口同步。

报告`docs/reports/W1-R6C.md`，给精确commit、正向包路径及最后verify成功、实际官方schema证明、
联合恢复强制门槛。root/集群写/真实恢复/宿主socket/数据删除禁令不变。
