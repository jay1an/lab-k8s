# 接手实验室算力平台

先看[现网范围](../STATUS.md)，再按[学生指南](../STUDENT.md)走一遍。日常检查、故障和回退见[值班手册](RUNBOOK.md)。时间统一用北京时间（UTC+8），系统日志可能使用 UTC。

## 第一小时

| 目标 | 做法 | 完成标志 |
| --- | --- | --- |
| 看清手上的版本 | 在仓库根目录运行 `git status --short --branch`、`git log -1 --oneline` 和 `python3 -IB scripts/operations/labctl.py versions` | 能区分当前代码提交、已发布组件、远端分支 |
| 跑一个不需要集群的检查 | 按[最小检查](../../scripts/review/README.md)安装依赖，在独立环境执行 `python3 -IBu scripts/review/check.py --only docs ops` | 所有选中组通过，找到对应日志目录 |
| 看见学生和管理员正在用的界面 | 按[本地验证](../../scripts/review/README.md)启动临时门户，两个浏览器配置文件分别登录 | 能从管理员开通操作跟到学生页自动更新，理解模拟环境停在哪里 |
| 跟进一次真实问题 | 在已授权的 01 运行 `python3 -IB scripts/operations/labctl.py doctor`，对照下方请求路径 | 能指出负责的服务、第一处可核对的证据和可能影响的人 |

中央目录是多人留下的集成工作树。按[版本选择和克隆步骤](../../CONTRIBUTING.md#每人独立目录和分支)准备独立目录，在个人电脑上核对 Git 提交号及组件清单。本轮稳定源码标记为 `v1.1.0`。同一标签中各组件可以来自不同的发布提交。查看[发布清单](../../scripts/operations/releases/README.md)和现场巡检结果，确认排查的版本。开发接手先使用临时环境，日常开发不依赖生产账号。机器缺少 `pip` 且不能修改系统时，使用[离线安装说明](../../scripts/review/README.md#离线准备-python-依赖)。

移交前，在开发机上先执行 `python3 -IBu scripts/review/check.py --preflight --committed --full` 核对环境。离线依赖齐备后去掉 `--preflight` 做完整验收。这个检查把当前提交解到空目录，验证已提交源码，排除本地未提交文件和旧构建产物的影响。保留 `target/committed-*/` 目录。核对 `summary.json` 中的提交号、检查范围和结果，防止把部分检查当成全套验收。登录截图、日志和现场回执不随源码外发。完整验收包含独立账号、首次登录和论文角色检查，使用本机准备好的测试程序。

需要发手册时用[交接打包入口](../../scripts/review/README.md#生成交接包)。它核对当前提交与同一轮完整验收，生成三种角色的手册、交互预览、入口自检工具和离线依赖。只发相应角色的手册，交接包不含运维凭据。

接手发布前，在完整 Git 仓库运行 `python3 -IBu scripts/review/service_builds.py`，按[离线重建检查](../../scripts/review/README.md#验证运维包)核对当前程序和每个后端服务各自的回退版本。上线和回退仍按清单一次只变更一个组件。这个步骤不需要集群权限。

接手账号服务时，按[账号服务交接](OPERATOR.md)先在空目录重建后台程序，再核对本机运维配置和读取凭据。

## 机器各自做什么

| 主机 | 日常职责 | 先注意什么 |
| --- | --- | --- |
| `lab-control-01` · `192.168.1.205` | Kubernetes 控制面、etcd、Runtime、内部 DNS、证书签发和分发、兼容网关、学生权限同步、归档和备份任务 | 控制面和这些后台任务仍依赖 01。网关迁走不代表能关机 |
| `lab-control-02` · `192.168.1.206` | HTTPS 主入口、Tailscale 子网路由、门户、Coder、Keycloak、Policy、Resources、服务数据库、Nextcloud | 保留给平台服务。`SchedulingDisabled` 是预期配置。生产网盘是 `lab-cloud/cloud-0`，01 的旧 Compose 保持停写 |
| `lab-t4-01` · `192.168.1.210` 和 `lab-t4-02` · `192.168.1.211` | 各两张 T4，承载学生计算和 Longhorn | 先确认运行的 Pod 和卷实际副本位置。个人盘为单副本，不能把两个节点当成两份数据 |
| NAS · `192.168.1.201` | 网盘个人文件、公共库、论文、备份目标 | 只提供文件存储。存在 UID 99 映射，只挂授权子目录，不把 NAS 根交给工作区 |

主入口均指向 `.206`。浏览器访问[门户](https://coder.lab.apple1ab.site/lab/)、[Coder](https://coder.lab.apple1ab.site/)和[网盘](https://cloud.lab.apple1ab.site/)，登录走 `idp.lab.apple1ab.site`。带有 `candidate` 或 `pilot` 的命名空间中有正式服务，用[巡检清单](../../scripts/operations/lab_health/cluster.py)确认用途。不要按年代或命名清理资源。

### 从网址找到实际进程

01 的 dnsmasq 把三个域名都解析到 02。02 上的 systemd 启动 [Caddy 网关](../../scripts/operations/control02/edge_release.py)，接收 HTTPS 请求，再按域名与路径转到集群内的 Service。各节点的 kubelet 通过 containerd 运行容器。Kubernetes 用 Deployment 维持网站和后台服务，用 StatefulSet 管理平台数据库和网盘。应用退出后可以重启，固定在 02 的单实例服务在整机故障时仍需人工恢复。

| 从哪里进入 | 请求到哪里 | 维护时看什么 |
| --- | --- | --- |
| `coder.lab.apple1ab.site/lab/` | 02 的 `lab-portal-candidate` | [React 和 TypeScript](../../web/lab-portal/) 经 Vite 构建。[Nginx](../../deploy/lab-portal-candidate/Dockerfile) 提供静态文件，Node.js 只在构建时使用 |
| 同域名的 `/api/v2/lab/platform/` | 02 的 `lab-policy` | [Go 权限服务](../../services/lab-policy/)处理账号、权限和任务等请求，读取[资源服务](../../services/resource-accounting/)。01 的 [Runtime](../../services/lab-runtime/) 负责执行任务和回报状态 |
| 同域名的 `/` 与其余 Coder API | 02 的 `lab-coder-official` | 官方 Coder 使用 [Terraform 模板](../../deploy/workspace-templates/)创建工作区并管理连接。[网页编辑器和 JupyterLab](../../deploy/workspace-templates/agent.tf.j2) 随工作区运行在计算节点上 |
| `idp.lab.apple1ab.site` | 02 的 `lab-idp-candidate` | Keycloak 在 Java 上运行，通过 OpenID Connect 统一登录。浏览器从门户或网盘进入即可 |
| `cloud.lab.apple1ab.site` | 02 的 `lab-cloud/cloud-0` | Nginx 转给 Apache 和 PHP。Nextcloud 同一个 Pod 内还有独立的 PostgreSQL 和 Redis。[论文归档](https://cloud.lab.apple1ab.site/apps/user_oidc/login/1?redirectUrl=%2Fapps%2Flab_papers%2F)是网盘内的应用 |

发给师生时使用完整的 HTTPS 链接。分享论文入口时使用[学生指南](../STUDENT.md#论文送审)的链接，直接复制登录后的网盘地址可能让未登录的收件人落到仪表盘。平台侧的 [Coder、Keycloak 和 Policy 三库](../../scripts/operations/platform-backup/backup.py)共用 02 的 `lab-candidate-r8/postgres-0`。核对运行版本、路由和数据库时可参照[现场复查](../reports/COORDINATOR-R263-ASSESSMENT.md)。

维护数据库时按[就绪检查](RUNBOOK.md#平台数据库维护)核对可写性、端点和原卷。02 故障时先判断是入口、单个服务还是整机失联。按[恢复手册](CONTROL-02-RECOVERY.md)隔离故障机，保留现有文件和卷，再决定是否需要还原。日常演练不接管线上流量。

## 按学生的动作读代码

### 从第一次登录到开出第一个工作区

1. 管理员在[用户与额度](https://coder.lab.apple1ab.site/lab/admin/users)选学生或老师、填账号和初始密码。[成员服务](../../services/lab-policy/internal/members/)在 Keycloak 建号并设置师生组，Coder 在首次统一登录时建档。系统内部的随机关联标识无需用户填写。资源按不可变的 Coder 用户 UUID 归属，平台管理员由 Policy 单独登记。
2. 首次进入[门户](../../web/lab-portal/README.md)时，[Policy](../../services/lab-policy/internal/store/registration_link.go)核对登录身份与原登记，再将选定的资源模板版本、关联和建盘任务一起提交。已有配置优先。老师或暂不开通计算的学生没有建盘任务。登录故障、回退范围与运维依赖见[账号服务](../../scripts/operations/r77/README.md)。
3. [Runtime](../../services/lab-runtime/README.md)核对命名空间、领取任务、初始化个人盘、上报回执。新盘进入已有 Longhorn 日备组。第一次日备回执与开发就绪是两个独立状态。
4. 学生选择环境，门户把选择传给 Coder 的[活动模板](../../deploy/workspace-templates/README.md)。交接时可以在干净目录运行 `python3 -IB scripts/operations/workspace_templates.py check`，在 01 用 `verify` 核对实际版本、参数和公共卷授权。官方 Coder 管理构建、代理连接、终端、SSH 和应用。Runtime 负责资源准入与状态回报，Policy 记录占用和释放。
5. [权限服务](../../scripts/operations/r79/README.md)在 01 核对并执行管理员给新学生选择的训练、实验盘、网盘项目与导师权限。门户首次登录关联计算身份，网盘首次登录关联本人目录。毕业前还会[检查论文状态](../reports/R80-PAPERS.md)，再复核工作区和训练已停止。停用后保留原盘、网盘文件和论文。
6. 从新模板打开的工作区包含[环境与训练命令](../../deploy/workspace-images/student-env/)。基础镜像、每个工作区的 Python 环境、共享个人目录和 GPU 任务的运行环境分别维护。升级模板不会替已运行的工作区自动换环境。

工作区列表展示异常时，先对照 [Coder 的当前构建](../../services/lab-policy/internal/coderaccess/workspace_list.go)和 [Policy 的最新规格](../../services/lab-policy/internal/store/workspace_bindings.go)。工作区、所有人、构建或模板版本对不上时，[列表](../../services/lab-policy/internal/httpapi/workspace_page.go)仍能显示官方状态，但不会沿用旧规格。已释放的临时卡还需确认紧邻的停止记录。

控制器的[配置回报](../../services/lab-runtime/internal/controller/namespace_reports.go)在重复确认成功时每 30 秒写一次，权限和挂载变动立即上报。Policy 在[一次只读事务](../../services/lab-policy/internal/store/runtime_snapshot.go)里读取账号和额度。核对资源回收时另查[工作负载清单](../../services/lab-runtime/internal/controller/inventory.go)和[释放证据](../../services/lab-runtime/internal/controller/release.go)。

[个人盘用量](../../services/lab-policy/internal/httpapi/disk_usage.go)来自工作区每分钟的上报。连续打开页面可复用 30 秒内的样本。超过两分钟仍显示上次采集时间，换盘后从头采集。管理员查看账号时只读已保存的记录。

### 从网盘选项目到取回结果

[目录选择器](../../deploy/platform/nextcloud/portal_link/)从本人的“我的项目”或“我的实验文件”返回选择。门户把前者转换成个人盘 `projects/` 下的相对路径，后者沿用交换盘来源。Policy 在提交和调度时核对账号、授权、卷及额度。

[训练控制器](../../services/lab-runtime/internal/training/)先用 CPU 准备项目副本，再为每台参与训练的机器各创建一个 Kubernetes Job。双机共用个人盘 `~/LabRuns/<任务编号>/project/`，只准备一次。主机日志是上级目录的 `console.log`，双机还有 `console-peer.log`。

[从历史任务继续训练](../../contracts/training-hardware.md#从历史任务继续训练)会新建任务目录。原任务的 `.lab-project` 记录初始项目路径，`packages` 存放按需安装的依赖。新任务只读挂载所选断点到 `/resume`，外部 `/input` 沿用原路径，内容可能变化。排查续训时先核对原任务、断点路径和日志里的起始步数。相关任务结束前保留原目录。若提示断点不完整，先确认选中了包含全部分片的目录。自动查找会排除提交时已存在的文件。旧任务无法判定来源时，请学生明确选择。对照[共用样例](../../services/training-hardware/resume/testdata/selection.json)和[单卡复测](../reports/COORDINATOR-R286-REVIEW.md#真实单卡验收)定位差异。

大数据目录以只读方式挂载，训练无需保留 CPU 工作区。代码副本与输入数据分开处理。独立任务和交互式 GPU 工作区共用容量。卡已分配但暂时没在计算时仍计占用。平台在任务终止且确认资源释放后归还额度。

同一资源池可同时各有一份[工作区和训练申请](../reports/COORDINATOR-R90-REVIEW.md)。训练请求填总张数，工作区扩额填增加的张数。实际训练权限由 [Policy](../../services/lab-policy/internal/store/training_authorization.go) 校验。只有学生明确选中的单次授权才会在任务分派时被使用。

学生问“为什么还没开始”时，先看[任务详情](https://coder.lab.apple1ab.site/lab/training)显示的缺口和两个期限。排队截止从提交时起算 24 小时，单次授权可能更早到期。管理员再查 [GPU 用量](https://coder.lab.apple1ab.site/lab/admin/gpu)，核对每台机器上的空闲资源。现场信息过旧时，[缺口计算](../../services/lab-policy/internal/store/training_wait.go)会省略数字。不要据此承诺启动时间。

选卡的约束、API 和扩容步骤见[训练硬件契约](../../contracts/training-hardware.md)。查同机多卡时先看单台余量。双机还要看已验证的机器组合和两边各自可用的显卡、CPU 和内存。继续定位时核对 [Policy 调度](../../services/lab-policy/internal/store/training_nodes.go)、[Runtime 校验](../../services/lab-runtime/internal/training/hardware.go)及[启动器](../../services/lab-runtime/internal/training/lab_runner/launch.py)。训练环境取决于任务镜像，节点上的驱动只说明兼容范围。

### 分清学生文件的保存位置

| 学生看到的对象 | 存放与读写 | 常查代码 |
| --- | --- | --- |
| 个人盘 `~` | 每人一卷，本人工作区共享，停止或删工作区后保留 | [个人盘任务](../../services/lab-runtime/internal/controller/home_task.go) |
| 网盘“我的项目” | 个人盘 `~/projects`。可新建和更新，删除或移动请在工作区进行 | [目录范围](../../deploy/coder-candidate/r50/cloud/internal/exchange/home.go) · [上传](../../deploy/coder-candidate/r50/cloud/internal/exchange/home_upload.go) |
| 网盘“训练结果” | 只读呈现任务项目副本，包括任务写在其中的结果 | [挂载](../../deploy/coder-candidate/r50/cloud/nextcloud/apps/lab_exchange_dav/lib/Mount/PersonalProvider.php) · [学生权限和撤回](../../scripts/operations/r79/README.md) |
| 网盘“我的实验文件”和 `/exchange` | 另一块个人卷的两个入口。修改、删除立即影响同一份内容 | [卷](../../services/lab-runtime/internal/exchangevolume/) · [网盘适配](../../services/lab-runtime/internal/controller/exchange_dav.go) |
| 网盘 Documents | 个人 Nextcloud 文件，数据在 NAS。工作区默认不挂这个目录 | [Cloud 迁移记录](../reports/CONTROL-02-STAGE.md) |
| datasets 与 models | 上传分块先暂存，后台在 NAS 发布，同名冲突不覆盖。计算端按授权只读 | [公共库与发布器](../../deploy/platform/nextcloud/library/) |
| 论文 | 只在网盘提交。学生有草稿和附件，导师按绑定查看送审版本，通过后自动送入归档队列 | [论文应用](../../deploy/coder-candidate/r45/thesis/lab_papers/README.md) · [接收与校验](../../deploy/platform/nextcloud/paper_archive/) |

本地网盘账号、OIDC 标识、Coder UUID、Linux UID 是不同标识。不能按同名目录猜测用户归属。公共数据、交换文件和论文送审的授权互相独立。网盘项目目录可以独立开通，选择实验盘时共用同一人的文件服务。[目录授权](../reports/R82-STORAGE.md)核对本人、卷和挂载编号。

### 在哪里管容量与授权

- 调整学生空间时，先辨认上表中的实际卷。个人盘和实验盘由平台管理，容量在 Longhorn 卷上生效。网盘中同一卷的入口不会额外增加空间。
- NAS 只提供存储，日常运维不依赖 NAS 管理账号。Documents 的账户权限由 Nextcloud 管，公共库和论文分别走各自的应用流程。UID 99 不能区分学生。新增限制应由应用或平台在写入处执行，不能把共享盘余量展示成个人额度。现有公共库仍支持大文件分块上传。
- 01 只从已挂载路径检查可用空间、备份记录和卷来源。遇到异常先核对[存储位置与容量](RUNBOOK.md#服务器或数据库目录余量不足)，不要改 NAS 的导出、属主、映射或配额。

## 新同学要改一处功能时

- 先写一条可观察的用户结果。例如学生刷新后仍能找回论文附件，或停止工作区后额度能回来。按[本地验证](../../scripts/review/README.md)选择组件。
- 接口同时看发送方和接收方。从[当前协议的索引](../../contracts/portal-apis.json)查找路由。改动后按[接口验证](../../contracts/README.md)核对注册、类型和消费端。学生可选用卡方式由[统一目录](../../services/lab-policy/internal/model/student_access.json)定义。
- 交接代码时说明涉及的组件、数据格式、所需权限、验证范围、恢复方式以及哪些步骤只在隔离环境执行过。提交与上线分开记录。
- 正式运维需要另一套准备。Git 不包含用户资料、凭据、恢复口令、离线镜像、历史发布目录或 `target/` 下的试点回执。缺少这些材料时先在原控制机核对保管位置，不能伪造回执、重复开通或重跑历史迁移。

[运维工具索引](../../scripts/operations/README.md) · [当前状态与验收](../STATUS.md) · [架构决策](../coordination/ADR-002-OFFICIAL-CODER.md)
