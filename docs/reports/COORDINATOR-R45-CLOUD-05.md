# R45 网盘第五轮复审

2026-12-14。上轮四项已通过。仅隔离环境执行变更。

- W2 94f67a44 合入中央 3e9ddd09，未部署。9 项单测、旧批次和保留名回归通过。中央在 cloud-thesis.sh 补回原脚本删去的学生归档拒绝和 MANIFEST.json 检查。真实隔离 Nextcloud 34.0.6 与 groupfolders 22.0.7 上，映射教师组、指定管理员、普通用户拒绝及“论文 #1.pdf”逐字节检查通过。尚未连接现场 watcher、实际学生组撤权或浏览器提交。
- W1 e9351d16 的中央回归 2 项、自测 5 项、已有挂载真实 OCC 应用和回退通过，公共写入 403。新建流程暂缓合入。[首次挂载测试](../../scripts/review/r45/cloud-first-mount.py) 在设置 readonly 前中断，两次均观察到成员及非成员 GET 200/200，重试后 200/404。回退在无交互环境收到 Delete this mount? [y/N] 并退出 1。仅授权 [W1 修复首次挂载](../coordination/workers/r45-cloud-05/W1.md)，其他 Worker 无新增任务。
- 现场只读检查确认两个目录来自 192.168.1.201:/nas，NFS4，99:99，0755。两个库各有两个 Bound PV，均为 ro、ReadOnlyMany，指向同一服务器的对应子目录。归档 watch、backup、verify、security 四个 timer 均 active，最近服务结果 success。未验证真实文件可见性或实际容器挂载。未改生产或写入 NAS。
- 联调前由操作者提供 scripts/operations/nextcloud-storage-inventory.py 的只读输出，核对旧挂载范围和存储边界，不重复执行授权。部署前保持关闭。
