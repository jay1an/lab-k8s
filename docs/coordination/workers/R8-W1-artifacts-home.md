# 原W1：真实集群隔离试点的产物、持久库和测试Home准备

沿用原W1分支/工作树，保全已完成内容，不新worker/分支。先读中央
`/home/jay1an/coder/development/docs/coordination/workers/ROUND8-CLUSTER-PILOT.md`。
R6运行包/恢复比较器及R7身份已验收，不返工旧功能；本轮为真实CPU→单卡试点补最终材料，
所有现场写留用户与统筹联合执行。统筹不代写产品。

1. 只读盘点已有官方Coder/Keycloak/PG镜像与本地OCI资产、节点缓存及runtime pack，记录
   amd64、真实digest/hash和来源；不因HEAD变了无理由重下依赖。比较相关源码hash，能复用
   的旧产物保留精确来源，变动的组件才重建。最终包在W2/W3共同集成ref冻结后生成。
2. 配套交官方Coder/Agent/CLI、Terraform/helper/三provider及实际Policy/Runtime/Resources
   运行来源。用已验收打包器，用户态可构建则构建；缺容器构建/节点导入条件就交精确联合
   步骤，不能把文件SHA冒充镜像digest。允许调用已验收Portal发布脚本统一产物，不修改web
   源码；不借Docker/containerd socket、不安装系统包或放宽权限。
3. 为全新候选账号设计独立持久数据库（Coder、Policy、IdP的归属与恢复分别写清）。
   不恢复旧生产数据，不改旧emptyDir，也不把R7 start-dev/H2当集群持久化方案。
   只复演受影响的本机空库初始化/私有恢复，不重复已过比较器全套或读取真实密码hash。
4. 临时NAS未到货可继续临时NFS，交**新测试根目录/两新用户Home**的可审阅操作包：
   注册表冲突检查后确定UID/GID/project，真正块/inode硬配额读回、导出范围、每用户
   Namespace的Retain PV/PVC与挂载证明。未知现有注册表需root只读时列联合项，不猜UID。
   无StorageClass不假设动态供给；不格式化或改旧目录权限，不把PVC容量当硬限额。
5. 验收脚本计划包含EDQUOT、跨UID拒绝、公共数据只读及停止/重建后Home保留；Scratch
   仍关闭。回滚保留候选/旧Home、PV/PVC、注册表和数据库，只停新服务/新导出精确片段。

交`docs/reports/W1-R8.md`、本机产物和输入清单、逐阶段联合操作/回滚文件；写当前真实
source_ref、通过/失败/未执行、最后哪些步骤需要操作员。不要把缺一项写成全部完成。
W2给账号/模板/身份输入，W3给Namespace/volume引用，最终包括W4登录/退出增量同ref合流，
再打Portal最终包，不能各造配置。当前盘点和存储准备继续，不必因界面增量返工。
不自动消息其他任务；不执行root、集群写/server dry-run、NFS/配额/挂载、真实库/系统服务/
网关/DNS/TLS/导入或切流。旧平台/已有Keycloak/4190已按用户确认退役，见中央退役记录；
卷、数据库备份、源码及当前R7候选保留，不自动重启旧服务、不覆盖旧数据。
