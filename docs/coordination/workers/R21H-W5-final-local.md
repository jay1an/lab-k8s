# 原W5：动态PV与真实执行入口验收

W2/W3小ref可组合后发，沿用原验收树。读中央ROUND21H-PILOT-READINESS，已过UI/身份/旧矩阵不重复。

先验四项W2：真实cmd读取LAB_HOME_BACKUP_TARGET、随机PG claim空/有任务/租约、settings PUT→desired、随机动态PV READY。不能手填Server.target、给PV改旧固定名或SQL造Ready。

新增真实生成initPod→真实AdmissionReview：活动受控任务允许；普通身份贴标签、错owner/PVC UID/镜像、旧Succeeded换PVC拒绝。核查CEL/配额支持初始化且不放开用户越权。Kube替身模拟CSI/Pod运行结果，产品自己执行/观察回报。

再验实际Policy+Runtime手动backup→READY/last_success、source为空拒绝/失败保时间、自动设置关联RecurringJob；原claim500阻断的租约/错owner目标补齐。W1读取13份OCI index指向的manifest/config/layer及全名，能被标准工具打开，不仅有根manifest文件；确认init镜像。

出W5-R21H，分清本机代码闭环与真实CSI/跨节点待验。无SHA全包/旧回退包/root/SSH/现场写/下载，不要求先安装整个集群。
