# 原 W1：交付计算 SSD 主机安装与核验包

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage` 原工作状态，从 `2817c38` 继续，不新worker/分支/工作树。中央 `/home/jay1an/coder/development`，读 `docs/reports/COORDINATOR-R16P-REVIEW.md`、`docs/coordination/workers/ROUND17-SSD-PILOT-PREP.md`、`docs/coordination/SSD-COMPUTE-FACTS-R16.md`。业务修复本轮接受，不重做已过同秒/lease/claim/恢复矩阵。

现在做**交付入口**：现有 `deploy/storage/ssd/install-ssd.sh --execute` 还只报“hook未启用”，不可让用户拿它安装。准备以下实际可审阅产物，但不执行现场操作：

1. 自包含真实运行入口，实例化真实Quota/Mount/NFS适配器和SSDClient/Runner，从受控配置取得backendId/node/UUID/root、身份/额度和受保护内部API token文件；禁止生产入口使用Fake类或任领任务。复用已接受quota-helper/存储代码与缓存依赖，准备版本目录和专用systemd配置，和现有Home服务/目录/端口隔离。
2. **只读预检命令**：两节点仅/data及允许UUID，检查它确为独立挂载且不同系统根，ext4项目quota特性/当前内核限额能力、需要的工具/服务、NFS端口/导出冲突、运行入口依赖和NAS目标挂载。权限不足明确unknown；不得预检时mkdir个人目录、启用quota、改mount/NFS/firewall或安装包。root只读检查若必要应是单独可审阅阶段，不能夹带写入。已有11月19盘点复用，不重复让用户发同一普通输出。
3. 阶段安装/验证/保数据回退，缺能力失败阻断。严禁自动格式化、分区、卸载/data、递归chown、启用未知磁盘特性或修改全局fstab；如果项目quota必须停机/重挂载才可启用，输出具体阻塞和另行方案。只创建核验后专用新根，实际限制应用并读回，未知不Ready。回退只停本次专用进程/撤本次导出和配置，不删用户文件、Home、已创建卷或备份。
4. NAS备份是受控文件挂载，给出真实备份目标核验；**不能用配置mounted:true替代实际挂载**。启动和每次发布前/运行期按必要边界验证源挂载仍正确，失挂载不可写到本地空目录或更新成功时间。默认不自行开启自动同步；NAS未到货仍用独立的control临时备份位置方案，不能接管Home目录。给W3明确挂载/目录/权限输入，不假定NAS加入K8s。
5. 运行包放 `target/ssd-pilot-r17/host-<id>`；普通用户本机验证配置拒绝/不变更默认预检/安装计划和真实入口依赖，假的内核必须标明。不要追求反复全树SHA；正常来源ref/必要镜像身份/最小制品完整性足够。先交运行入口/配置小提交及handoff供W3，再完成包。

handoff字段参照共同安排，真实UID/GID/project/额度/预算及token源待联合输入时明确required，不用样例填成Ready。小容量32/48MiB仅建议，不现场分配。源码/报告 `docs/reports/W1-R17.md` 写准确包路径、默认预检、root步骤、阻塞、验证和保数据回退。

仅离线准备/自有临时数据，不root/SSH/kubectl/真实库/Secret/实际/data/用户文件/导入/部署/自动消息，不操作中央.kube/private。新下载无必要不做，必要按缓存→大陆镜像→官方→最后代理，总5MB/s共锁。W3同时准备平台包，W5最后验包，用户sudo在统筹组织的后续窗口。
