# 原W3：补Home实际执行闭环，接Longhorn备份

现在并行开始，沿用`/home/jay1an/coder/worktrees/w3-round6-joint`，只改Runtime、受控模板及所属部署/测试。读中央`docs/coordination/workers/ROUND21F-OFFLINE.md`。R21的PVC投影与备份parser保留，尚缺实际领取、观察和回报产品链，不全部归为等真实CSI。

先独立做Controller/执行循环；最终消费W2 `contracts/r21/HANDOFF-R21F.md`小提交、W1 `deploy/longhorn-pilot/HANDOFF-R21.md`真实CRD字段，不等镜像全下载。

先完成一条Home链：真实Policy desired→Namespace Ready→本人单个RWX PVC→按后端领取任务→检查owner/PVC UID/PV/driver/class/Bound/实际capacity及初始化权限结果→带正确lease/attempt回报Policy。仅Bound或apply成功不足以证明用户Home可写；新空盘初始化采用受限路径及登记身份，不递归chown已有文件、不让普通workspace特权、不全局放松准入。保持`/home/<短名>`和多workspace共享，stop/delete保留。

实现扩容实际观察回报；等待中显示pending，API超时/LIST失败/卷未绑定不报READY。既有同名旧NFS PVC的StorageClass不能原地改成Longhorn，遇到冲突明确阻断，不自动删旧盘，转换留统筹部署窗口。部署RBAC及内部服务角色凭据通过独立Secret引用接清楚，不能用runtime token冒充storage角色或明文写token。

第二小提交完成手动Home backup任务执行→标准LonghornSnapshot/Backup→观察进度/错误/完成→W2回报；按owner/claim/PV/任务代次关联，重启幂等。自动设置映射标准RecurringJob，禁用后停新计划，停workspace不删既有卷/备份。目标未配置明确失败或阻断。用所选版本真实CRD schema字段，别只给手造spec.volumeName的parser样例；与W2约定成功时间来自确认完成的备份。

本机测试用真实Controller+Policy HTTP与受控Kube替身，先跑新申请无手补desired/READY的闭环，再验未Bound、错owner、初始化失败、增长未生效、backup进度/成功/失败/重启。替身可模拟CSI结果，但产品需自己读结果并回报。真实RWX/写满/权限及恢复留节点上线，保持原CPU停止退账一条必要回归。无sudo/SSH/现场写/下载；报告`docs/reports/W3-R21F.md`。
