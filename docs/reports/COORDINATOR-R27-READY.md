# R27：定向验收通过，Jupyter模板已发布，门户单镜像待导入

2026-11-29，新加坡时间。已读W3 b1fe895/产品461bada、W4 c994c35/产品7c7006b，
合流至232cc97（产品4c452f6及768cf03）。没有新worker或重复旧矩阵/SHA审计。

## 独立复测

- Terraform fmt/validate及catalog目标4/4通过：旧环境不生成Jupyter，新环境生成script/app，
  两者保留VSCode，未知环境拒绝；实际发布配置只新增environment_jupyterlab管理map。
- 工作区UI目标4/4通过；已看W4局部fixture截图，资源配置单行、辅助说明，无假“已分配”字段。
- 中央从实际模板抽取Jupyter启动脚本，用原缓存诊断镜像、私有rootless user/net namespace、
  根只读、capabilities全空/noNewPrivileges、UID/GID31011和31012、各自合成Home/tmp运行。
  两身份的同路径/api/status和/lab均HTTP200，实际解释器为/opt/jupyterlab/bin/python。
  仅追加wait模拟长期Agent保持后台app存活，未访问用户卷或真实集群；容器/进程已回收。
  result中的137是清理阶段TERM等待后强制回收，不是健康阶段进程异常退出。
- 原W3报告仅普通本机UID/镜像系统Python的测试边界由上述额外两UID测试补充；没有称为
  真实工作区的Coder HTTPS/Jupyter端到端通过，该项须工作区择时更新后验证。

证据target/review-r27/jupyter/runs中的spec/result/config，模板检查及Portal构建日志各自保留。

## Jupyter模板已上线

同模板68050cc3…的新活动版本 **c2e8547b-71c1-48c0-89fc-41b7bee656e9**，旧793165ff保留。
沿用当时现网全部变量，仅新增environment_jupyterlab：旧VSCode环境false、diagnostics-r26 true。
环境ID/image/default、五参数、Home、配额与VSCode开关不变，没有用样例profile覆盖现场。
官方inactive import succeeded后核验再激活，正常成员实际读到活动版本；import预览资源确有
owner-only jupyterlab及code-server。旧环境不会误显示Jupyter。

现场刷新当前只有blush与B ivory两份运行Pod（magenta此前已不在，不能沿用旧三份基线）；
20PVC与这两份Pod UID/spec/Running保持。blush仍在793旧版且运行，不自动停止/升级/重启。
用户保存进度并择时更新blush后才会生成新app；不得因“worker完成/OK”自行启动或更新。

## 门户更新包（尚未上线）

目录 `/home/jay1an/coder/development/target/prepare-portal-r27`：

- 仅Portal OCI 21.5MiB，manifest `bc4817ea2bdf184297ce11d2f6560e5cb4448bc60e255601fb89302809a295c7`；
  生产构建232cc97、fixture=false/dirty=false，使用缓存pull=never/network=none，无下载。
- 控制节点单镜像导入脚本默认只读检查通过；唯一Portal部署实际server dry-run通过。
- 新PLAN保留当前20PVC/两运行Pod，未覆盖R26历史基线。
- Runtime/Policy/数据库/Coder/网关/网络不在本次Portal更新范围，不重复导入计算节点镜像。

用户控制节点终端：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-portal-r27/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-portal-r27 --role control --execute
```

应imported=true/count=1/services_updated=false；sudo仅因节点镜像缓存需要终端权限。
收到后统筹执行portal_release_r27.py check/publish，仅滚动门户，再核正式HTTPS新资产/文案与基线。
不把模板已发布写成门户文案已上线。所有worker暂无新任务，保.kube、W5、用户文件/预算和旧路由。
