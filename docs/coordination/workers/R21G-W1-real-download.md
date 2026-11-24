# 原W1：使用现有工具真正补镜像缓存

现在开始，原工作树`/home/jay1an/coder/worktrees/w1-platform-storage`，只改longhorn-pilot、自有缓存及报告。读中央ROUND21G-CLOSE-LOOPS及复核报告。

下载已由R21授权，不必等新批准。你树中已有`deploy/workspace-images/cuda/fetch-oci.py`：Python+curl `--limit-rate 5000000`、OCI/续传/中央锁可复用；无skopeo/crane不构成阻塞。提炼到Longhorn专用下载入口，不能原样跑硬编码CUDA或固定默认代理，不能改正在进行的旧下载。按原镜像源优先/实际amd64/tag/共享锁形态/单队列限速逐镜像缓存13项，保OCI工具自身正常校验，不额外做SHA发布流程。报告实际完成/失败/可续传路径，不能只交拉取计划。

从缓存官方1.13.0 chart/CRD及必要官方源码补精确Snapshot创建触发/ready时间、Backup成功状态/完成时间、Volume CSI handle关联、RecurringJob与卷的关联；给W3可直接消费的小handoff。核对metadata label与spec label用途、share-manager放置约束，不以“等安装后再看”代替能离线核实的schema。

为控制节点临时NAS准备简短开机检查：指定地址存在、/data已挂载、nfs-server和2049可用；说明当前启动绑定地址失败的重试方式。只准备，不现场改服务/导出/网络。不另写全平台安装器。报告W1-R21G。
