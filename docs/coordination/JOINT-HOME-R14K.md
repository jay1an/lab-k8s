# R14K/R14L实际Home接入：已完成

2026-11-18，用户已执行终端更新，统筹现场及网页验收完成。最新结果见 [R14L验收](../reports/COORDINATOR-R14L.md)。此前host/resume/update命令均为已执行历史，不需要重跑。

私有包 `/home/jay1an/coder/development/target/prepare-home-r14k`：Runtime源码ba52af9，实际Python执行器2464889，安装版本r14l-2464889。特权helper仍固定在已验证的r14k真实路径；配置/凭据/文件/原绑定保持。

- 管理员、成员Home均READY，各100GiB；UID/GID分别10000、10001，project分别100000、100001。
- 两用户NamespaceReady、各一对Bound Retain PV/PVC及两份NFS导出真实存在；管理员额外独立内核get证明100GiB硬限制。
- 管理员真实浏览器6项、成员与配置操作8项通过；成员页面提交后不手动刷新自动READY，普通成员请求管理员接口403。
- 六候选服务1/1、三个存储unit active；原12PV/12PVC身份及规格保持，原24CPU/64GiB/3工作区/100GiB预算保持。

证据位于包内 `evidence/{executor-updated,home-ready,host-executed,two-homes-ready,browser-home,browser-member-home,live-preservation}.json` 和三张Home截图。旧失败历史保留，没有手写READY或SQL改状态。

原Policy只读Coder凭据到期前已通过官方本机管理API续期，新到期2026-11-25 14:54:30 SGT，仍精确三读取scopes；主入口OIDC-only不变。

下一步为两owner限定准入、CPU模板/版本登记和真实工作区创建/停止/删除保留文件与权限测试。客户端NFS挂载、受控小额度越限、扩缩容和终端/IDE尚未实测；Home已用容量仍未知。暂停时只停自己的执行服务，保留所有文件、配额、注册表和Retain卷；不要批量删除Namespace/PV/PVC或停止共享NFS。
