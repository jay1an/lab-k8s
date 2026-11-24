# 原W3：实现初始化producer并消费真实W2/W1

现在开始，原工作树`/home/jay1an/coder/worktrees/w3-round6-joint`；只改Runtime、模板及所属部署/测试。读中央ROUND21G-CLOSE-LOOPS。先直接读该总安排里的W2/W1绝对handoff路径，文件已存在；不因自己checkout没有拷贝而停止接线。

第一小提交实现受控Home初始化执行/观察：新空PVC按登记UID/GID验证实际写入/所有权，用所选CSI支持的fsGroup或受限初始化任务；把结果关联owner/PVC UID/task，自己观察后报告W2。若需准入例外只能限受控初始化身份/该owner pending claim，不能放开普通workspace。禁止手填Initialized:true、直接撤掉门或递归chown已有个人文件；旧同名NFS claim冲突继续明确阻断。

随后消费W2本轮真实backup claim/report/设置契约。正确管理lease及进度，不能只claim一次后丢task等租约过期；backup接口异常不得让已独立完成的Home/Namespace链无法继续。没有实际路由时不能以假200宣布完成。

修备份相邻必失败项：从PV CSI volumeHandle定位Longhorn Volume，不能直接假定PV名就是卷名；先按1.13.0真实schema触发并观察Snapshot ready，再启动Backup。source_snapshot_at当前null必被W2拒绝，必须读真实快照时间；缺完成时间不可time.Now()造证据。状态字段按W1实际schema/官方来源，而非自建假fixture。

自动设置实际创建/更新并关联标准RecurringJob到该用户卷；关闭只停未来计划不删历史。观察手动及自动结果并更新Policy最后成功时间。保每owner一PVC、本人多workspace共享/停止保留。

先跑真实W2 HTTP+Runtime+Kube替身的申请→初始化→Ready，再跑Snapshot/Backup→Policy成功及自动Job开关。替身模拟CSI结果，产品自己读/回报，不手发Ready跳过缺失代码。真实RWX留现场。无sudo/SSH/现场写/下载；报告W3-R21G。
