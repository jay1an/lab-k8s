# 原W1：修执行器真实语义并接任务循环

继续c4dbaf0原工作树/已有分支，保留W5未跟踪QA与已交CUDA制品。先读`COORDINATOR-R16F-REVIEW.md`及`SSD-COMPUTE-FACTS-R16.md`。两compute盘点已到，不再请求同一probe或以缺root停止编码。

1. **先独立小修六目标**：`scripts/review/fixtures/r16f-w5-mount-protection.py.txt`与`r16f-storage-consumers.py.txt`。数据根父级符号链接/根盘回退必须零副作用拒绝；区分实际mountpoint=/data与storageRoot=/data/lab-ssd，按节点＋挂载点＋UUID核验，不只比较盘符或目录存在。使用既有fd/no-follow安全树思路，不能只resolve后继续用会跟链接的路径mkdir。注册、扩容、状态、备份等操作不能在掉挂后仍写根盘/报Ready。
2. 目录的project ID和继承必须真正assign并读回，按统一UID/GID发布归属并核验，再允许READY/NFS。`limit`与`check_quota`只验证记录，不能代替目录绑定。失败/重放核验实际对象，保留身份/文件，不递归接管旧数据；用FakeQuota的project/owner适配器验证调用，真实EDQUOT另联合。
3. NFS受管片段由完整SSD登记生成，注册第二用户不能移除第一用户，也不覆盖Home/其它片段。核对导出入口与执行模式，不能用FakeNFS ready掩盖计划模式或缺实际权限。
4. 平台备份元数据和用户文件树分离，原名manifest.json及空目录可恢复，连续备份不冲突/覆盖旧代次；保持失败不发布、保最近成功和live_file_copy真语义。加入真实临时文件备份→新目录恢复及失败/变动/符号链接目标，不以模块存在代替数据读回。
5. **随后继续任务循环，不停在模块**：W2先交`/internal/v1/storage/ssd/tasks/...`及完整task小ref，客户端与server路径、revision、状态、bytes/MiB、lease续租一致；实际循环领取→执行→回报，重启/重复/旧代次不会重做错误目标。复用已有runner的内部代理处理，内网不走继承代理；不要先向错误endpoint发送服务token。
6. W2 API/节点预算/调度由W2负责，不替其实现；你提供受保护的节点/挂载/配额/UID/project/导出与备份结果。客户端没有完整task前继续本地执行核，不等全后端。主机安装器可保持默认只预检，但需真实版本化入口/配置/白名单和明确待联合步骤，不安装或索取sudo。

交`docs/reports/W1-R16G.md`：六目标、真实临时文件恢复、真实W2 task回报链分别给结果和小ref。无root/现场/SSH/kubectl/真实用户目录/新worker/自动消息，不重做旧镜像/下载/SHA。
