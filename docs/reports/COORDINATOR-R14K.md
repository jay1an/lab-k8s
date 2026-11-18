# R14K：真实NamespaceReady与盘级配额通过，Home目录修正后续接

2026-11-18，新加坡时间。**两名测试用户的资源空间已真实就绪，盘级配额预检通过，三个存储服务已启动；Home首次任务因目录模式错误失败，尚未READY。** 两处统筹安装问题已修正，已准备仅修目录并正常重试的resume步骤，等待用户终端执行。下面保留具体现场过程。

## 代码和真实接口验收

- W1 `69b4f98` 合入中央 `d9e6356`：多用户导出保留、exportfs续行解析、未验证导出拒绝READY；存储服务55项、存储工具55项通过，前轮UID恢复/绑定保护保留。W1关闭。
- W3 `07934cb` 合入中央 `ba52af9`：LimitRange的route/body都带当前owner Namespace；controller fake对非法路径返回404。project/controller/leader检查通过，W3关闭；W2/W4继续关闭，不新增worker。
- 新增真实API验收入口 `scripts/review/r14-runtime-api-dryrun.py` 和 `cmd/lab-runtime-review`。用实际Runtime SA权限对所有投影逐个做server dry-run，再走完整controller：**27次写请求均dryRun=All，全部通过**。Policy回报仅进本机fixture，没有用测试将真实NamespaceReady置true。结果 `target/review-r14k/real-api-after/result.json`。

## 已实际推进

第一次导入后的现场暴露LimitRange路径缺Namespace：只创建两Namespace/Quota，Runtime被暂停保留。上述修订通过后已准备并执行新的联合包：

`/home/jay1an/coder/development/target/prepare-home-r14k`，产品源码 `ba52af9`，Runtime镜像 `localhost/lab-runtime@sha256:a5f61976b6b9b9cddce42e29c2a9c83818ea7c6a77b9c5239de33b8a95b4e634`。离线复用底座，编译revision/clean与amd64已核实，不重建Policy/Portal/工作区镜像。

用户已终端执行host步骤1—3：

- 新Runtime已实际更新并完成全套两owner投影；**两用户namespace_ready=true**，各PVC=1/requests.storage=107374182400。这是Kubernetes容量预算，尚非磁盘硬限额。
- 最小存储RBAC和独立storage SA凭据已创建；两Namespace PVC权限允许，创建Namespace/读取Policy Secret权限拒绝。不把管理员kubeconfig交给执行器。
- `/opt/lab-storage/releases/r14k-ba52af9`、私有配置、后台服务定义与专用空目录已准备；尚未启动三个服务、未创建实际个人卷或领取原Home任务。Policy/Portal、网关/证书和所有旧数据保留。

## 主机预检失败及已完成的操作修正

Host步骤3的quota verify退出非零。组装配置使用 `/opt/lab-storage/releases/current/quota-helper`，而现有 `protected_helper` 严格拒绝任何符号链接祖先。current正是安装器创建的版本链接，配置与保护规则不兼容；这是统筹操作包的遗漏。

已修正 `home_ops.py`，不削弱保护：

- helper固定为 `/opt/lab-storage/releases/r14k-ba52af9/quota-helper`；
- 仅允许已知current路径转为同一冻结release，其他现有配置不同继续拒绝；不删除/覆盖用户文件或重建安装版本；
- verify非零时仍保存完整只读检查JSON和明确blockers，避免丢失报告；
- 用真实保护函数配合根目录元数据替身复测：旧链接拒绝、固定路径接受，配置模型验证通过。文件 `evidence/helper-path-correction.json`。

已更新同一私有包并请用户终端重试同一host命令，仍属于已授权同一阶段。此记录时等待该重试，没有把路径修正的本机验证写成实际内核配额通过。

### 同入口重试后的实际结果与目录修正

用户重试后，真实 `host-quota-ready.json` 已确认：ext4 project/quota特性、prjquota挂载、内核accounting/enforcement均true，NFS active；三个systemd服务均active。helper路径修正实际生效。

原Home任务首次领取后进入FAILED，实际DB错误 `STORAGE_UNAVAILABLE: existing administrator directory mode differs`。主机安装器在umask=0077下用mkdir(mode=0755)预创建存储根，实际生成0700，而存储契约严格要求0755。再次属于统筹安装脚本问题；没有弱化执行器校验或删除文件。

已修：新目录mkdir后显式chmod到契约模式，并做真实临时目录回归（旧0700、新0755）。新增 `--phase resume` 只校正当前root-owned专用根（不递归）、保持现有服务运行，通过正常HTTPS OIDC/CSRF管理员接口重新处理这份Home申请，再读取实际内核限额。FAILED任务保留为历史，后台正常生成可领取的新代次；UUID/已分配POSIX身份/文件不重置。

重试接口脚本 `scripts/review/r14-retry-home.py` 默认只读；真实登录检查已确认管理员UUID、FAILED状态及被审核task ID，未提前POST。它限制所有请求/form action/redirect到现有两个HTTPS origin，验证原CA，使用标准CookieJar/官方OIDC/CSRF，不导出Cookie或密码。实际POST仅在resume且失败任务匹配时执行，不直接写SQL或伪造ready。无浏览器调试端口依赖。

已请用户执行专用resume命令，不再重导镜像或重做部署。配额启用不等于该Home已建成；只有后续HomeReady与per-project kernel readback都通过才宣布成功。

## 后续验收和保留边界

成功必须有 `home_ready=true` 与 `kernel_quota_verified=true`，并核对 `evidence/{host-quota-ready,home-ready,host-executed}.json`。中途imported或Pod1/1不能替代实际Home完成。真实网页验收脚本已准备，待主机步骤成功再运行。

当前无模板/准入/工作区/GPU或网关变更；两用户24CPU/64GiB/3工作区/100GiB目标与原pending任务保留。Home接入通过后继续另一用户、实际挂载、CPU创建停止删除保Home及权限试验。工作区阶段需核对既有Coder RO凭据到期（原记录为2026-11-18 15:03:46 SGT），必要时按原官方管理凭据轮换，不重建身份。
