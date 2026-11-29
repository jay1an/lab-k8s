# R28 helper已安装，后续启动自动有界等待旧占用释放

2026-11-29，新加坡时间。用户执行终端安装后，updated.json确认helper_updated=true、
services_restarted=false、workspaces_restarted=false，组件来源5416237。
只读安装器再次检查确认新文件与既有metadata对应项一致，没有再次运行execute。

对**已安装路径**/data/lab-candidate-r8/runtime-pack/bin/lab-policy-helper实际运行回环黑盒，
10/10通过：精确原因重试成功、身份/body一致、一次成功JSON；其他拒绝/无效JSON不重试；
SIGTERM及时取消；100ms总期限约0.105s非零退出且无迟到成功。
测试使用合成身份/自有127.0.0.1服务，没有调用真实Policy写接口。

在Coder容器内以其默认用户只读stat /opt/lab/runtime/bin/lab-policy-helper，inode/size/mode
与宿主新文件相同，证明目录PVC挂载已看到新文件，无需任何服务重启或模板再次发布。
没有按worker报告建议重启Runtime，也没有触发新的工作区stop/start来测试此功能。

当前20PVC UID/spec及blush/B ivory两个Pod UID/Running保持。两账号正常HTTPS OIDC登录，
个人盘READY，Agent connected；blush的Jupyter连接ready，实际Coder认证/api/status仍200。
旧a2保持stopped。测试结束只退出本次自有会话，没有修改用户数据、权限/配额、网关或网络。

新版对previous_instance_still_live这一精确短暂冲突，默认总等待最多90秒且可取消；
其它拒绝不重试，旧实例未确认释放仍不能放行。尚未额外制造真实停止竞态，下一次用户自然
停止/启动时会使用已安装新版，不以模拟通过冒充再次运行真实生命周期。

证据：target/prepare-helper-r28/checks/updated.json、evidence/{coder-mount-visible,
preserved-after,member-live,installed-boundaries}.json。原三文件备份仍在before/。
所有worker本轮关闭、暂无新任务，无需新的终端操作。Portal R27/Runtime R26/Policy R25、
模板c2e8547b保持；NAS仓库、开发网络/VPN仍未新增，保.kube/W5/个人文件/旧路由。
