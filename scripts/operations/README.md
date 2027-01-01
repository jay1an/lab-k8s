# 运维工具索引

普通开发看[本地验证](../review/README.md)。值班先读[接手指南](../../docs/operations/HANDOVER.md)和[常见故障](../../docs/operations/RUNBOOK.md)。以下命令从仓库根目录执行。脚本按当时环境保留，不能按目录编号从头重跑。

## 日常检查

快速查看用 `python3 -IB scripts/operations/labctl.py doctor --brief`。所有检查照常执行，只列异常、留意项和合计。`access`、`dav` 和 `control` 也支持 `--brief`。排查服务版本、采样时段等细节时去掉该参数。

| 命令 | 执行位置 | 读取内容 |
| --- | --- | --- |
| `python3 -IB scripts/operations/labctl.py versions` | 有当前代码的电脑 | [版本清单](lab_health/release_info.py)列出[平台各组件](r71/versions.py)、论文接收和批量导出程序，无需网络。加 `--markdown` 输出最新验收报告末尾“发布记录”的表格。加 `--json` 查看完整摘要。现网仍需单独验证 |
| `python3 -IB scripts/operations/labctl.py access` | 实际访问平台的客户端 | DNS、证书、门户、Coder、网盘、统一登录及匿名请求边界 |
| `python3 -IB scripts/operations/labctl.py doctor` | 01 的日常运维账号 | 入口、Kubernetes、控制面近期异常、服务和路由、显卡采集与[历史记录](lab_health/gpu_history.sql)、存储、备份、学生权限结果、01 的常驻和定时服务 |
| `python3 -IB scripts/operations/labctl.py dav` | 01，有网盘应用执行权限的运维账号 | [个人网盘证书](../../docs/reports/R84-OPERATIONS.md)与逐条 TLS 连接校验，未登录学生账号 |
| `python3 -IB scripts/operations/labctl.py traffic` | 01 的日常运维账号 | [交互式工作区收发量](../../docs/operations/RUNBOOK.md)，含内网流量，近 24 小时汇总 |
| `python3 -IB scripts/operations/build_history.py status` | 01 构建账号 | [检查历史产物、构建库和权限同步程序](../../docs/operations/RUNBOOK.md#01-构建与恢复)，不逐字节读取归档 |
| `python3 -IB scripts/operations/release_history.py lab-runtime --verify` | 01 发布账号 | [只读核对当前和三份回退模板及程序](../../docs/operations/RUNBOOK.md#线上回退与保留数量)，Policy 用 `lab-policy` |
| `python3 -IB scripts/operations/release_cache.py --audit` | 持有离线程序包的账号 | [核对本地原始分片和可执行文件](../../docs/operations/RUNBOOK.md#移出可重建的历史程序)，不访问集群 |
| `python3 -IB scripts/operations/labctl.py control` | 已有集群读取权限的运维环境 | 检查控制面、[网络管理进程和发布缓存](../../docs/operations/RUNBOOK.md#网络管理组件内存告警和发布缓存)，额外从当前 etcd 容器近 24 小时日志统计延迟，并核对最近一小时的慢请求与定期压缩重叠的条数，最多 2 万行 |
| `python3 -IB scripts/operations/labctl.py control --student-cache` | 01，批量开通或扩容前 | 逐个空间查看[个人网盘程序副本](lab_health/dav_cache.py)和含中心的合计上界，只输出汇总，不改授权和发布预算 |
| `python3 -IB scripts/operations/labctl.py control --sample 60` | 01，有 API 指标读取权限 | [间隔采样](lab_health/control_sample.py)查看新增请求、[读写耗时](lab_health/control_latency.py)、限流和慢写，对照本段 etcd 计数与慢请求日志，区分 ConfigMap 列举、存储读取和缓存核对，支持 10 到 600 秒。加 `--disk` 可同时[逐秒对照两块盘](lab_health/disk_window.py) |
| `python3 -IB scripts/operations/labctl.py control --disk` | 01，已有 sysstat 记录 | 在控制面检查上增加[磁盘采样对照](lab_health/disk.py)。对照[慢同步和请求延迟](lab_health/etcd_log.py)所在时段的读写与等待时间。只读现有记录 |
| `python3 -IB scripts/operations/platform-backup/check.py` | 01 的原部署账号 | 平台三库、etcd 定时计划、快照近期时间和已有的恢复记录 |

`labctl.py` 使用 Python 标准库。`doctor`、`dav` 和 `control` 还需要 `kubectl` 指向 `lab-gpu-cloud`。`doctor` 和 `dav` 检查个人网盘证书时需要 `openssl`。`doctor` 检查本地挂载、系统服务和运维账号的任务。不要改用没有相同用户环境的 root。普通巡检不登录学生账号、不改集群、不读取 Pod 日志。只有 `control` 读取上述日志，输出不包含原文。用 `--json` 可获取结构化结果。健康检查返回码 `0` 全部通过，`1` 有留意项，`2` 有异常或参数错误。请保留原退出码。

`doctor` 对 02 和计算清单里的每台机器各请求一次节点统计。只报告系统盘及指定服务卷的容量和文件索引余量，原始统计不写文件。定位方法见[服务器或数据库目录余量不足](../../docs/operations/RUNBOOK.md#服务器或数据库目录余量不足)。

### 在没有仓库的电脑上检查入口

值班人员用当前发布对应的源码执行 `python3 -IB scripts/operations/package_access.py`。[打包工具](package_access.py)会输出一个带门户版本号和文件摘要前缀的 `.pyz` 文件。同一门户版本可以保留多版验收工具。文件内只有入口检查、输出格式和门户版本信息。工具沿用 [access](lab_health/edge.py) 的固定地址、系统 DNS 和证书验证，不使用账号、浏览器 Cookie、代理或集群配置。

客户端需要 Python 3.10 或以上。在校外网络接入实验室 Tailscale 后，用 `python3 -IB 文件名.pyz` 运行。Windows 可用 `py -3 -IB 文件名.pyz`。用实际文件名替换示例中的文件名。加 `--brief` 只列需要处理的项目，或用 `--json` 输出结构化结果。Linux 上已用独立目录核对单文件和仓库命令的 12 项结果一致。

门户发布后重新生成文件。若拿旧版本复验，可能只有前端版本不匹配。测试不登录、不自动发回结果，也不判断当前设备是否真的在校外。远程验收还需要按[值班手册](../../docs/operations/RUNBOOK.md)确认浏览器操作。

## 正式发布与核对

先用 `python3 -IB scripts/operations/r71/backend.py --help` 等命令查用法。查看帮助无需 01 的账号、集群配置或本地回执，不创建发布锁。真正执行旧版联调、切换和回退时，[现场适配层](r71/rollout_tools.py)才加载试点绑定，并核对集群与原始授权范围。查当前服务状态优先用 `labctl.py doctor`，从干净源码复现工作区用 `workspace_templates.py check`。

这些是本次发行的专用入口。`check` 可能构建候选文件或调用服务端预检。`verify` 可能登录授权验收账号、核对模板回执、执行浏览器和目录检查。两者都比日常巡检更深入。`stage`、`prepare`、`release`、`test`、`cleanup`、`move`、`restore`、`rollback` 等动作可能写数据或改变线上状态。先核对具体脚本和当前版本。

| 对象 | 脚本及实际验证方式 | 变更和恢复范围 |
| --- | --- | --- |
| 后端 | [backend.py](r71/backend.py) `verify` | 核对已识别的运行组合。再用 `labctl.py doctor` 对照目标版本。按[相邻状态](r71/versions.py)发布。已有学生记录时保留处理队列和支持这些记录的版本，见[回退范围](r79/README.md) |
| 学生权限与毕业 | [consumer.py](r79/consumer.py) `verify` | 01 运维账号核对后台、安装包与运行记录。按[账号维护](r79/README.md)处理重试和升级 |
| 统一建号 | [directory.py](r77/directory.py) `verify` | 检查登录域、专用客户端、组、门户登录和 Coder 首次建档设置。日常建号在[用户与额度](https://coder.lab.apple1ab.site/lab/admin/users)办理 |
| 门户与网盘退出 | [cloud_logout.py](cloud_logout.py) `--verify` | 使用专用账号检查两台设备和各自的门户、Coder、网盘会话。`--check` 先核对配置。[故障处理](../../docs/operations/RUNBOOK.md#门户退出后网盘仍能访问) |
| GPU 观测 | [telemetry.py](r72/telemetry.py) `verify` | `verify` 逐台核对清单上的采集器和 Resources。`check`、`stage`、`release`、`check-restore`、`restore` 默认只操作读取服务。单独更新采集器须明确加 `--component collectors`，其旧版缺少选卡详情，须先停用选卡再回退采集器 |
| 门户 | [portal.py](r71/portal.py) `verify` | `build` 重建固定提交，`check` 预览，`release` 切换。先 `check-rollback` 再决定是否 `rollback`。[按文件复用并核对当前和历史资源](../../docs/operations/RUNBOOK.md#门户历史页面与回退) |
| 工作区模板 | [workspace_templates.py](workspace_templates.py) `check`、`preview`、`build`、`verify` | [从源码构建 CPU/GPU 包并只读核对线上模板、镜像、公共卷授权](../../deploy/workspace-templates/README.md)。[R79 迁移工具](r79/account_templates.py) 只用于复核[历史发布](../../docs/reports/COORDINATOR-R79-TEMPLATES.md) |
| 环境目录 | [catalog_release.py](r71/catalog_release.py) `--series r79 verify` | 校验兼容目录、模板登记、账号范围和运行工作区。`prepare` 只在切换前用 |
| 交互式工作区联网 | [workspace_web.py](r74/workspace_web.py) `verify` | 核对出向范围和停用状态。真实验收和暂停见[联网说明](../../docs/reports/COORDINATOR-R74-WEB.md) |
| 师生入口 | [academic.py](r74/academic.py) `check` | 门户新建账号首次登录自动显示。旧账号或变更组后用 `sync` 更新展示标记 |
| 网盘服务上限 | [dav_students.py](r75/dav_students.py) `check r22a` 或 `check r22b` | 个人盘接入期间保留 1 核。改上限会重建服务，先核对 [R76 前提](r76/README.md) |
| 个人盘接入 | [personal_dav.py](r76/personal_dav.py) `qa verify` 和 [views.py](r76/views.py) `qa verify` | 仅适用于早期三名授权成员。新学生的目录和实验盘由[权限队列](r79/README.md)处理 |
| 网盘扩展 | [cloud_release.py](cloud_release.py) `verify` | 一并核对论文、门户跳转、个人盘服务和公共库。`inspect` 与 `preview` 用于切换前，`stage` 暂存，`release` 在空闲时切换。回退前先查下方网盘版本顺序 |
| 论文接收 | [paper_receiver.py](paper_receiver.py) `check` | 在 01 上检查并在临时目录演练，不读写论文。升级和回退见[值班手册](../../docs/operations/RUNBOOK.md#01-归档接收器更新) |
| 网盘批量导出 | [paper_export.py](paper_export.py) `check` | 从 01 核对 02 实际挂载的只读程序、卷绑定和网盘配置。`prepare` 演练，`install` 与 `rollback` 会短暂中断网盘，见[导出程序换版](../../docs/operations/RUNBOOK.md#02-网盘论文导出程序更新) |
| 论文恢复验证 | [paper_recovery.py](paper_recovery.py) `--latest` | 取得正式回执并完成后续日备后，由 01 管理员按[日备复核步骤](../../docs/operations/RUNBOOK.md#复核正式论文的日备)操作。只恢复至临时内存盘，核对后移除副本 |
| 旧构建包 | [archive_images.py](r71/archive_images.py) `verify` | 单查三份固定路径的 GPU 离线包，均已纳入 `build_history.py status` 和全量 `verify`。`restore` 需系统盘有足够空间，保留数据盘副本。无须定期重读几十 GiB |

发布环境依赖原控制机、已准备的工具和镜像、授权验收身份、Git 历史及 `target/` 下的本地证据。[发布入口](maintenance_lock.py)遇到短暂的后台检查会等候最多 10 秒，超时即退出。多个锁只取到一部分时先放开再等，不会重做已开始的发布。持续占用时先核对已有任务状态。不要并发切换组件，也不要删除锁或伪造已通过的回执。从新电脑直接执行发布脚本不属于接手检查。

### 训练服务切换

换维护者或编译机时，先按[重建说明](../review/README.md#验证运维包)核对当前和回退程序。01 的正式发布脚本读取[数据盘中的服务程序](../../docs/operations/RUNBOOK.md#01-构建与恢复)，其他开发目录读取本地 `target/r58`。程序缺失时按固定提交临时编译，01 的正式发布使用数据盘临时目录。确认完整摘要一致后才保存。同名内容不同或无法验证会中止，保留原文件。不要为通过检查覆盖旧构建或删除归档。`r58/build.py` 的直接入口只用于早期 R58，当前程序用 `scripts/review/service_builds.py` 复核。

从 `r139` 升级的顺序为 `r181`（Policy）、`r182`（Runtime）、`r190`（Policy）、`r199`（Policy）、`r207`（Policy）、`r223`（Policy）、`r229`（Policy）、`r234`（Policy）、`r250`（Runtime）、`r256`（Runtime）、`r258`（Runtime）、`r259`（Policy）、`r269`（Policy）、`r270`（Runtime）。先用 `backend.py verify` 确认起点，只执行尚未完成的步骤。每步在 01 依次执行 `python3 -IBu scripts/operations/r71/backend.py check <目标>`、`stage <目标>`、`release <目标>`、`verify <目标>`。回退按同一条路径反向执行，每次只变一个服务。先核实没有进行中的训练或学生权限办理，保留工作区和持久卷。

Policy R207 用同一次数据库快照读取额度、授权和占用。临时增额只计实际借用的卡数，旧版总额授权仍按池计数。R199 使用合并查询读取成员列表。R207、R199 和 R190 共用数据库 0043，均可搭配门户 R204。回退到 R199 后，并发变更时的额度显示和临时授权明细可能重新出现偏差。

R223 先升级 Policy 并验证，再切门户。新的成员额度编辑器只向 `PATCH /admin/users/{id}/settings` 写有改动的字段，随请求携带详情中的设置版本。升级期间旧页面提交会返回冲突，请刷新页面并重新核对。回退时先退门户，随后按需回退 Policy 并刷新页面。两者在不同版本时成员设置可能暂时只读。不要把部分额度提交给旧的整表替换接口。

R229 沿用门户 R223 和数据库 0043。发布前后核对[磁盘归属](../../docs/operations/RUNBOOK.md#账号与磁盘归属异常)。它在已有的实验盘回执中保留原卷标识，撤权再开通时仍需核对原卷。若退回 R223，保留回执，暂缓实验盘恢复和个人盘迁移，直到重新启用归属校验。此次更新不需要重建个人盘或补发权限。

R234 更新 Policy 后再切门户 R235。两者共用[工作区规格用例](../../services/lab-policy/internal/model/testdata/workspace_sizes.json)，沿用 0043。先确认没有正在办理的训练和成员变更。验证门户列出的 CPU、内存与工作区提交规格一致。回退先恢复门户 R223，再退 Policy 至 R229。保留现有额度和回执。回退期间使用整 MiB 容量，避免旧版为小数 GiB 少计 1 字节。

R250 保留现有权限、备份和调和间隔。切换前用 `r79/consumer.py verify` 检查权限后台，`backend.py stage r250` 会验证网盘文件清单并记录对应的 Runtime 版本。切换后复查同一后台，核对 [Runtime 的读取规则](../../services/lab-runtime/README.md) 和命名空间、磁盘绑定。回退到 `r234` 时只更换 Runtime，沿用 R234 的 Policy。

R256 用现有 Runtime 上报[个人盘副本位置](../../docs/operations/RUNBOOK.md#个人盘副本位置过期)。`backend.py check r256` 先预演一对[只读授权](r71/location_access.py)，`stage` 只在缺少时创建。授权只给 `lab-runtime-system` 的 `lab-runtime` 服务账号列举 `longhorn-system` 的 `replicas.longhorn.io`。同名对象配置不一致或存在其他绑定时停止。先核对再处理，不扩大全集群权限。切换后相隔一分钟核对两次 `labctl.py doctor`。回退先执行 `backend.py check r250`，按相邻步骤恢复 R250。回退后新位置停止更新，但原备份仍会执行。只有长期停用此功能且核实没有其他引用时，才清退这对专用 RoleBinding 和 Role。

R258 先更新训练运行器。R259 的 `stage` 会检查或创建专用的用量 ConfigMap。随后由原采样账号运行 `python3 -IBu scripts/operations/r75/schedule.py refresh` 更新程序，保留原有定时表。等待一轮，确认 [doctor 的已挂载盘计数](../../docs/operations/RUNBOOK.md#个人盘和实验盘用量)完整，再 `release r259` 与 `verify r259`。先验证网盘选择器和后端，再发布门户。操作记录见[训练与磁盘验收](../../docs/reports/COORDINATOR-R260-REVIEW.md)。

回退时先检查并回退门户，暂留新版选择器兼容旧标签页。退 Policy 前要确认新格式的任务已结束或由本人取消，含排队中的单脚本或公共库输入任务。回退到 `r258` 后，Policy 不再读取挂载用量，原工作区流量统计和数据盘仍可用。不要关停已有的采样或备份任务。

门户自 R191 起依赖从 Policy R190 开始支持的训练编号核对。先切换并验证 Policy，再切换门户。回退时优先只回退门户。旧版页面不能中止正在使用的授权。若必须退回旧版 Policy，请先暂停管理员撤销操作，避免旧版服务接受过期确认。

Runtime 会把启动程序写入 Job。切换时旧服务刚启动的任务可能无法由新服务接手。[发布工具](r71/dispatch_guard.py)先与 [Policy](../../services/lab-policy/internal/store/training_dispatch.go) 协调，取得同一张训练表的调度锁，再核对任务。已经调度的任务阻止发布。切换期间新提交的任务可以取消，尚未开始的准备和训练不占额度，切换完成后随下一次轮询开跑。队列原有的等待上限不变。持锁期间不锁表，已有任务照常上报和回收。

遇到“无法确认训练调度暂停状态”时，先用 `backend.py verify` 核对实际运行组合和训练队列。脚本退出会断开持锁连接，数据库也会关闭空闲超过五分钟的该连接。不要改任务状态或强行释放锁。确认任务与实例后再从相邻步骤继续。

### 历史任务续训

当前执行包从 `r286` 切到 `r287`，只换 Runtime。回退执行包时只需按[训练服务切换](#训练服务切换)回到 `r286`，不用回退门户。在线版本用 `backend.py verify r287` 核对。可在测试环境按[双机验收记录](../../docs/reports/COORDINATOR-R287-REVIEW.md)复测。

从 `r284b` 起，按 `r285`（Policy 拒绝分片）、`r286`（Runtime 排除原始输入）逐步发布，数据库保持 0050。每一步都要先核对线上状态，等待在途训练完成。门户 R286 在两项服务都通过后更新。回退先用门户的 `check-rollback` 和 `rollback`，然后逐步退到 `r285`、`r284b`。保留训练与授权记录。旧版存在[错误选择断点的风险](../../docs/reports/COORDINATOR-R284-ASSESSMENT.md)，降级期间请明确指定完整目录。

从 `r282` 先切 `r284a`（Runtime），验收旧接口，再切 `r284`（Policy），最后切 `r284b`（Runtime 复核目录分片）。每一步都走 [backend.py](r71/backend.py) 的 `check`、`stage`、`release`、`verify`，按[训练服务切换](#训练服务切换)操作。Policy 执行增量迁移 0050，服务通过后再用 [portal.py](r71/portal.py) 依次 `build`、`check`、`release`、`verify`。保留网盘 R281 和已有训练环境。

从 `r284b` 继续回退时，先在对应版本的门户做 `check-rollback` 和 `rollback`，等训练和学生服务操作完成，再按 `r284`、`r284a`、`r282` 回退服务。保留数据库列、任务历史、断点及新旧结果，旧服务不展示续训信息。复核[续训回执](../../contracts/training-hardware.md#从历史任务继续训练)与[实机验收](../review/live_gpu/qwen/README.md)，禁止用用户项目做变更测试。

### 资源模板与模拟积分

- 从 R259 开始，先按[训练服务切换](#训练服务切换)升级到 R269，核对数据库 0046、原有账号权限和学生开通记录。0044 比较升级前后的训练资格，0045 保存模板和登记引用，0046 建立独立的模拟账。中途失败时保留已提交的迁移，查明差异后继续同一步。
- 再升 R270。旧 API 不接受新的容器时间字段。控制器切换前等待正在进行的训练结束，核对已有授权和卷。
- 从 R270 依次执行 [backend.py](r71/backend.py) 的 `check r272`、`stage r272`、`release r272`、`verify r272`。只更新 Policy，沿用数据库 0046 和 Runtime R270。发布时从[验收身份](verification_accounts.py)配置 `LAB_POLICY_GPU_VERIFICATION_OWNERS`，仅影响月报中的“验收”标记。标记不改变身份、权限、教师关系或模拟记录。手动部署时该项可选，填写以逗号分隔的 Coder 用户 UUID。
- 从 R272 依次执行 `check r274`、`stage r274`、`release r274`、`verify r274`。Policy 通过 0047 保存历史，复用已有显卡采集源和验收标记。Runtime 保持 R270。验证现网读数持续推进，缺测部分应留空。详情见[历史口径](../../docs/design/GPU-CREDITS.md#如何读历史趋势)。
- [portal.py](r71/portal.py) 依次 `build`、`check`、`release`、`verify` 发布 R276。以 R275 为前一版本，见[版本记录](../../docs/reports/COORDINATOR-R276-REVIEW.md#回退)。先在预览里核实管理员的实况、月报和四种历史粒度、验收账号的明细与学生访问边界，切换后再复查。旧标签页需刷新。
- 先核对个人明细、管理员模板页和[月报](../../docs/design/GPU-CREDITS.md#怎样判断额度是否合理)。如出现 `GPU simulation evidence unavailable`，按操作类型、数据库返回码和实际运行记录排查，保留现有证据。模拟记账异常时不要清空额度或修改授权。
- 回退先用 `portal.py check-rollback` 和 `portal.py rollback` 切回 R275，继续采样和模拟记账。需要回退后端时，先用 R275 的发布脚本回到 R273，再用 `backend.py` 同样按四步切回 `r272`。保留 0047 和已采数据。旧后端停止写入历史，恢复后若跨越采样间隔上限则按缺测处理。更早版本见[前一轮回退](../../docs/reports/COORDINATOR-R273-REVIEW.md#回退)和[兼容检查](r71/service_compatibility.py)。不要删除版本、回执和账单来跳过检查。

### 早期选卡版本的发布顺序

以下仅用于追溯旧版本。当前后端不能跳到 `gpu-api`。回退见[账号与权限](r79/README.md)和[版本清单](r71/versions.py)。

先核对采集器和 Resources，再从 `workspace` 经 `gpu-runtime`、`gpu-api` 到 `gpu`，最后发布门户。每步只允许切到[相邻状态](r71/versions.py)。版本预检需要当前控制机的实际状态，不能拿旧回执替代。

回退时先预检并回退门户。确认新旧页面均无提交中的任务，等训练任务清空，执行 `python3 -IBu scripts/operations/r71/backend.py check gpu-api`。实际切回 `gpu-api` 会关闭新请求的选卡能力，保留新版二进制及历史记录。若确需回退二进制，再从 `gpu-api` 依次退到 `gpu-runtime` 和 `workspace`。保留数据库新增的列和历史。切换后核对已运行的工作区、账号额度和有效任务。采集器可保持升级状态。

## 个人盘和实验盘上传

[个人盘验收](../review/README.md)用专用账号实际上传代码、运行训练、核对权重、过滤项与目录打包。项目和结果沿用个人盘备份。

[正式网盘上传验证](../review/r73/upload.py)使用专用验收账号和独立随机目录。加 `--browser` 测页面，`--timings` 额外测试 1、8、32 MiB 的写入和下载。只在需要核对上传时运行。详情见[测量和提速候选](../../docs/reports/COORDINATOR-R73-EXCHANGE.md)。

[共享盘性能对比](../review/r73/dav_trial.py)用于复现 [R73](../../docs/reports/COORDINATOR-R73-EXCHANGE.md) 两个历史版本之间的差异。它使用独立临时卷。两个二进制文件参数只代表当次对照版本，不能直接当成当前服务。

核对现网先运行 `python3 -IBu scripts/operations/labctl.py doctor`。网盘服务的基础镜像和运行程序需要分别核对。

- 同时开放实验盘和项目目录时，容器用 [DAV 镜像](exchange_images.py) 启动，由初始容器校验并装载[组合服务程序](../../services/lab-runtime/internal/davrelease/release.json)，运行路径为 `/opt/lab-release/app`。它已包含 [64 KiB 合并写入](../../deploy/coder-candidate/r50/cloud/internal/exchange/fs.go)。R73 中单独打包的候选镜像没有承担线上服务。
- 只开项目目录的学生使用[独立项目程序](../../services/lab-runtime/internal/davrelease/projects.json)。只开实验盘的学生沿用镜像入口。核查时应按账号的开通方式核对，禁止为追求摘要相同而替换程序或增开网盘权限。

## 学生训练示例

日常门户验证从浏览器下载 [train.py](../../services/lab-runtime/internal/training/examples/train.py) 和 [train_ddp.py](../../services/lab-runtime/internal/training/examples/train_ddp.py)，与固定提交逐字节比对，不提交 GPU 任务。

[双卡实机验证](../review/r72/ddp_probe.py) 用 `--verify` 在两台机器依次检查隔离 Pod 的 CUDA 库、驱动、两个进程、模型及退出。要验证真实申请、网盘和回收，见[验收账号流程](../review/README.md)。这些操作实际使用 GPU。

只有改过脚本或训练镜像、需要真机复验时，才在有授权的控制机单独执行 `python3 -IBu scripts/review/r58/gpu_trial.py --student-example`。这会用一个临时命名空间和一张空闲 T4。脚本读取当前 Git 提交的样例，检查工作树副本与提交一致，不挂学生卷。核对误差下降、CPU 上加载权重、用卡归零和临时资源清理。保留日志中的示例摘要，与门户浏览器下载记录比对。`--verify` 是旧版多场景测试，包含超时和内存不足用例。

### 网盘扩展的版本顺序

日常用 `labctl.py dav` 检查挂载，用 `cloud_release.py installed` 核对网盘四个扩展和回退副本的摘要。`verify` 增加验收账号、导师视图与六种屏宽的空白表单检查。浏览器同时核对静态文件和缓存地址，避免只在新浏览器中正常。

本次只更新 `portal_link` 目录选择模板和一个带版本的样式文件。保留前一版静态资源，脚本绑定事件、标记当前盘后才显示切换按钮。核对相邻版本及变更文件见[固定版本](r71/versions.py)与[发布清单](cloud_release.py)。

先用 `cloud_release.py inspect` 和 `preview` 确认现场，再执行 `stage`、`release` 和 `verify`。等待访问日志和连接空闲。实例、文件、服务组合或账号库结构与预期不同就停止。回退时用 `restore` 恢复前一版目录选择器，核对旧页面的资源路径和实际字节。复查同名的项目目录、数据目录能分别选择。论文、个人文件和共享库内容保持原状。

涉及论文应用的变更另用 `python3 -IBu scripts/review/cloud_transition.py` 在隔离网盘验证旧表单、分片续传、跨版本复审和回退编辑。

论文应用另有[缓存和上传验收](../../deploy/coder-candidate/r45/thesis/lab_papers/README.md#上传与缓存)。若有尚未交接的审批决定，先查[归档交接](../../deploy/coder-candidate/r45/thesis/lab_papers/README.md#追踪一次送审)。01 的[接收器和恢复验证](../../docs/operations/RUNBOOK.md#01-归档接收器更新)独立维护。

## 专项资料

- [平台数据库就绪与隔离恢复](recover_02.py) · [恢复手册](../../docs/operations/CONTROL-02-RECOVERY.md) · [门户压缩、校验和回退](../../docs/operations/RUNBOOK.md#门户历史页面与回退)
- [平台三库与 etcd](platform-backup/README.md) · [控制节点迁移](../../docs/reports/CONTROL-02-STAGE.md) · [网关与 Tailscale](../../docs/reports/CONTROL-02-EDGE.md)
- [工作区读取凭据续期](../../docs/reports/CODER-READ-RENEW.md) · [个人盘](../../docs/reports/COORDINATOR-R49-HOME.md) · [交换盘与停用流程](../../docs/reports/COORDINATOR-R50-LIFECYCLE.md)
- [论文送审](../../docs/reports/COORDINATOR-R48-LIVE.md) · [公共库与论文页面](../../docs/reports/COORDINATOR-R59-CLOUD.md) · [当前版本与验收](../../docs/STATUS.md)

早期 `control02/` 是迁移记录。旧 Docker 容器和迁移前的 Nextcloud 脚本不能作为生产重启入口。R57 的[临时维护会话](../../docs/reports/COORDINATOR-R57-MAINTENANCE.md)已经结束。
