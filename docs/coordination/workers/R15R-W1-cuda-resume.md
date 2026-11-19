# 原W1：恢复下载，交实际CUDA镜像

沿用原worktree/分支a28288f。CPU导入固定身份及入口修订e5729a7已通过，关闭，不重做CPU镜像或全版本测试。

统筹查看时下载器已经退出：日志最后curl401；约2.16/5.16GB完整blob，尚无CUDA成品。报告“仍在后台”已不成立。请恢复自己这项未完工作：

1. 下载器入库到自己的镜像目录；短期registry token按需刷新/401重试，不把Authorization、完整命令参数或token打进异常日志。报告只保留状态码与blob进度。
2. 保留完整blob与.part，支持真正Range续传并确认服务器206；不能仅把“跳过已完成blob”称断点续传。修复OCI布局：index引用的manifest必须落在对应blobs/sha256路径，最后使用本地buildah真正读入验证，不以index.json存在当成功。
3. 仍走Mac10.0.0.180:7890、中央绝对下载锁、单队列总<=5,000,000 B/s；不换成未限速buildah在线pull，不要求用户重发驱动或新授权。失败如实记录并续接，不删已完整缓存。
4. wheel的Python ABI要与最终镜像一致，现candidate cp312而进度报告写cp313，两者需统一；下载依赖闭包后离线构建新cuda-dev，保留原r15k。复用当前工具/入口原则，凭据不入镜像。
5. 交实际OCI及nvcc/torch导入、sm_75静态/编译验证；无GPU时get_arch_list空值不作不支持证据。镜像tag12.8.1不等于nvcc组件必须逐字12.8.1。真正T4运行留统筹。

交 `docs/reports/W1-R15R.md`，分清正在运行/已失败/已完成的实际进程状态。无root、节点SSH/kubectl/集群写/导入/个人Home操作；不启动新worker或自动消息。
