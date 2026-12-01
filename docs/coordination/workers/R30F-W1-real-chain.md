# 原 W1 R30F：改真实 Longhorn CR 链并交可运行采样入口

沿用原树/分支，从自己47087bb继续；读中央docs/reports/COORDINATOR-R30-REVIEW.md。
原6项与NFS真0正例已过，不重做镜像/配额/权限/历史矩阵。本轮尚未发布。

1. 当前Volume.status.replicas是假fixture结构。真实链是登记owner/claim→PVC.spec.volumeName→
   PV.spec.csi.volumeHandle→Longhorn Volume及独立replicas.longhorn.io（spec.volumeName关联）→
   Replica.spec.nodeID/diskID/diskPath。Node.status.diskStatus按登记磁盘名索引，内有diskUUID/
   diskPath；Node.spec.disks含path。正确匹配/校验磁盘，未知不造路径。用明确longhorn.io资源名，
   不能把core Node当Longhorn Node；RBAC补replicas get/list。校验PVC/PV claimRef、UID、namespace/
   owner，拒绝错绑定；不信workspace/attach/share-manager节点。多副本保留，失败/重建状态如实。
2. NFS缺bytesUsed现仍fresh，需区分完整真实0和缺失/null/非法数值/失败；读失败不报新有效样本。
   复用可信Registry读取/配置绑定，不另建忽略身份的raw registry通道，不扫描文件或改配额。
3. 消费原W2正式contracts/r30/HANDOFF.md（ca82f15/后续R30F）：准确生成owner_id、volume_name、
   backend_kind、usage.project_id/used_bytes/source=project_quota/observed_at，及location。
   内部measurement可以保留，但必须有明确adapter，不能将volume/measurement直接POST。
   W2将修missing/null与原子写入；缺路径与unavailable语义和W2对齐，不以空值假成功。
4. 交实际可运行的observe-once及周期发送入口/配置草案（可复用现有CLI/服务），按可信targets/
   registry工作，使用既有适当内部身份。受控origin、超时、有界重试与信号退出，凭据文件不打印；
   不走provision/READY任务，不改Home状态，不为了采集挂盘或启动workspace。只交代码/默认关闭的
   unit或接入方案，安装部署留中央；不能仅交类和handoff JSON便称链路完成。

使用中央scripts/review/r30-observer-probes.py的真实结构样例与失败日志作回归；若最终入口名改变，
说明测试适配方法而不改判据。添加真实PVC/PV/volumeHandle/Replica分离的正例和错绑定负例，
并把实际生成的请求交W2合成API接收验证（不是真实集群）。W1/W2各在本地用自有fixtures，
不自动消息。交小提交、可执行入口示例、真实格式handoff、docs/reports/W1-R30F.md。
不sudo/部署/读真实账号、Secret或用户文件，不新worker/下载/SHA审计；保旧数据/运行工作区。
与W2/W4可以同时修，最终你的真实producer输出先交中央接W2再接W4。
