# Worker 提示词

**R15修订：原W1–W4继续按 [ROUND15-FIXES.md](ROUND15-FIXES.md)，不新增worker。** [中央真实验收](../../reports/COORDINATOR-R15.md)。静态CEL部分已真实5项通过，保留；W3先修Go UPDATE并修实际catalog输入，W1做可执行离线cpu-dev，W2补幂等/发布校验与可执行型号授权契约，W4修表单并完成审核交付/版本/型号页面。中央新增回归留存，不删除/弱化；不重做Home、认证旧矩阵或整包SHA，root与现场写仍留统筹。

**R15复用原四worker，先W3小修再CPU；并行新增环境目录。** [总入口](ROUND15.md)和[设计](../IMAGE-ENVIRONMENTS-R15.md)。W3按R15-W3先独立提交R15A真实CEL默认字段修正；W1镜像/工具/统一限速下载，W2增量契约与申请后端，W4按契约中文目录/申请页面。不要恢复旧轮任务或重做Home，不新开worker，统筹负责实际部署。

**R14L所有worker已验收关闭，现场Home也已完成。** [结果](../../reports/COORDINATOR-R14L.md)。用户更新Python执行器后，管理员和成员均READY/100GiB，管理员有独立内核读回；真实页面14项通过，成员Home提交后自动刷新就绪，权限拒绝正确。旧数据/预算保留，服务只读凭据已续期。暂无新worker任务；下一阶段由统筹准备复用模板和CPU工作区联合验收，不重做Root Home安装、镜像或旧矩阵。

**R14K所有原worker本轮已验收关闭，暂无新派工。** [最新结果](../../reports/COORDINATOR-R14K.md)。W1多用户NFS/读回及原恢复通过；W3全namespaced投影/真实API27次dry-run通过。两用户资源空间、盘级配额与三个后台服务已接通。统筹安装器的helper快捷路径已修、目录umask问题也已修，专用resume将正常重试Home；不把安装问题重新派给worker，不新增worker/旧矩阵/整包SHA。Home尚未READY，数据保留。

**R14J仅原W1：[NFS多用户交付与读回](R14J-W1-nfs-delivery.md)。** [结果](../../reports/COORDINATOR-R14J.md)。W1原52项/真实UID恢复、W3 MicroTime与相关Runtime检查已通过；W2/W3/W4关闭，不重做。新3项真实Provisioner/ExportManager失败：第二人覆盖第一人导出、exportfs续行漏解析、MISMATCH仍完成READY缓存。只补这条末端接线，不新增worker/现场写/旧认证或全包SHA。统筹同时准备单Runtime导入恢复，Home安装阶段已明确阻断，原数据保留。

**R14H当前仅原W3/W1，各补一处实际缺口。** [现场报告](../../reports/COORDINATOR-R14H.md)。W3：[Lease MicroTime](R14H-W3-live-lease.md)（真实API9位拒绝/6位通过，新Runtime已暂停0）；W1：[真实绑定UID的中断恢复](R14H-W1-bound-uid-resume.md)（上轮完整绑定保护已过，保留它，只补保存证据恢复）。W2/W4关闭、Policy/Portal已上线且真实浏览器7项过，不重派/不新worker。不要重做wire/前端/全包SHA，不现场写。Home尚未READY。

**R14F验收后仅原W1：[删除前完整绑定保护](R14G-W1-delete-guards.md)。** [结果](../../reports/COORDINATOR-R14F.md)。W2旧pending升级和W3真实wire/执行输入已通过关闭，W4已过暂停。W1原48项及原3恢复回归保留，新3负例仍允许维护错误卷，必须在改quota/删对象前拒绝；不重写状态机、不新增worker、不重跑旧认证/全包SHA。统筹同时准备/联合部署已过的控制服务，存储resize等待本补修；不将NamespaceReady写成HomeReady。

**R14验收后只原W1/W2/W3小范围补修，W4暂停。** 从 `coordination-round14-review-v1` 开始，读[验收](../../reports/COORDINATOR-R14.md)。提示词：[W1幂等恢复与绑定](R14F-W1-recovery.md)、[W2旧队列升级](R14F-W2-upgrade.md)、[W3 wire与A包](R14F-W3-wire-bundle.md)。不重派已过publisher/前端/完整认证矩阵，不新增worker。五个中央功能回归失败必须修到通过，不能删断言；Home未实际部署。

**R14按用户新需求恢复原W1/W2/W3/W4四位，不新开。** 从 `coordination-round14-start-v1` 开始，读[本轮分工与四份提示词](ROUND14.md)及[共同容量契约](../../../contracts/R14-HOME-QUOTA.md)。W1硬配额调整、W2原子任务、W3 Runtime/真实执行包及发布小修、W4异步目标/实际显示；不要沿用旧“只W3/其余暂停”的历史任务。Home与NamespaceReady必须真实接通，不能只交组件测试。root/现场写留联合，不重做整包SHA和旧认证矩阵。

**R13G：只原W3继续，其余暂停。** W1实际安装包5项通过，W4已上线。交原W3 [免费版发布与权限收尾](R13H-W3-free-publisher.md)，起点 `coordination-round13g-review-v1`；读[实测报告](../../reports/COORDINATOR-R13G.md)与现网无template_rbac许可的公共fixture。不新增worker、不重做已过功能/整包SHA，不现场写。

**R13F：W4已上线并通过实际网页，仅原W1/W3按R13G补修。** [验收](../../reports/COORDINATOR-R13F.md)。交原W1：[实际安装入口](R13G-W1-installed-entry.md)；交原W3：[发布参数/权限与CA](R13G-W3-publish-inputs.md)。起点 `coordination-round13f-review-v1`。W2/W4不派工、不新增worker；不重测已过刷新/身份/整包SHA，不读live私密/现场写。Home仍未READY。

**R13已合流但未通过，仍只原W1/W3/W4小范围收尾。** [实际结果](../../reports/COORDINATOR-R13.md)。提示词：[W4后台刷新保留表单](R13F-W4-background.md)、[W3真CPU/可执行导入](R13F-W3-executable.md)、[W1候选安装/内部接线](R13F-W1-install.md)。W2不动、不新增worker、不重做旧矩阵/整包SHA；没有本轮现场部署或root操作。

**R12W4三项界面修订已上线验收，四worker本轮均关闭/暂停。** [最新结果](../../reports/COORDINATOR-R12W4.md)。真实网页10项通过、原Caddy静态路由已接入，Portal1/1、采集2/2；W1/W2关闭、W4关闭、W3暂停。不要重派本轮或新开worker，不重做旧矩阵/整包SHA；待用户下一步反馈再按范围派工。

**R12恢复原W1/W2/W4，不新增worker；W3暂不启动。** [本轮反馈](../PORTAL-REVIEW-R12.md)。提示词：[W4先退出和资源页](R12-W4-portal.md)、[W2身份配置](R12-W2-identity.md)、[W1真实GPU](R12-W1-resources.md)。用户要求快速开发+目标功能测试，取消例行整包SHA/重复发布封装；不重跑旧矩阵，不改live/root/私有数据。三者可并行，统筹合流部署和真实页面验收。

**A1五服务已上线，继续暂停四worker。** [服务器验收](../../reports/COORDINATOR-A1.md)和[实际配置](../executed/A1/README.md)已交付，19协议/17服务器检查通过；待用户Mac配置CA/域名后联合看页面。不重派旧部署/身份任务，不恢复已退役演示，不自行启动Home/Runtime/工作区或进行旧数据迁移。

**A1现场范围已获批准，仅用户与统筹执行，四worker保持暂停。** [执行记录](../../reports/COORDINATOR-A1.md)。当前等待用户终端sudo完成固定主机步骤；成功后统筹继续已批准服务/身份/入口接线，不需重派旧任务或新开worker，也不授予worker现场写权限。

**A1准备完成，四worker仍暂停，无需新开。** [统筹准备验收](../../reports/COORDINATOR-A1-PREP.md)通过本机36项/现场只读9项，独立候选CA已按用户选择本地签发。后续由用户与统筹确认[本阶段具体范围](../JOINT-A1.md)再执行服务/入口接线；尚未A1部署，不重派旧身份/镜像/页面任务，不据此授权worker现场写。

**A0首次真实集群基础阶段完成，四worker继续暂停。** [现场验收](../../reports/COORDINATOR-A0.md)通过，新PG与持久卷/三库/初始备份已就绪。无需重做旧任务或新开worker；后续准备按已执行配置接业务服务与入口，不重放A0或覆盖旧卷。

**R11F已验收关闭，四worker暂停。** [中央8/8独立验收](../../reports/COORDINATOR-R11F.md)，定位 `coordination-round11-identity-accepted-v1`；不重发下方Keycloak修复，不新增worker。下一步由用户与统筹确认并执行[首次集群A0基础窗口](../JOINT-A0-R11F.md)，worker不因此取得root/现场写权限。

**当前仅原W2：[Keycloak生产只读启动修订](R11-W2-keycloak-readonly.md)。** [统筹实测](../../reports/COORDINATOR-R11.md)：Portal实际镜像已在只读根启动，Keycloak原始26.8.2会在启动时写程序目录而失败，需要预构建优化镜像。沿用原W2分支，不新增worker；W1/W3/W4暂停，不重做R10四镜像或旧身份矩阵。新模板/准入/正式集群仍未部署。

**R10已授权构建完成，继续暂停四worker，无需新开。** [本轮验收](../../reports/COORDINATOR-R10.md)，定位 `coordination-round10-build-accepted-v1`：四镜像归档实际内容4/4，静态helper编译与来源校验通过，交付包58文件全SHA通过。下一现场窗口由用户与统筹准备真实输入/回滚后确认；不重复下方旧封装修复，不因有镜像摘要就宣称集群已部署。

**R9E已验收关闭：四worker暂时均无需执行新任务。** 见[统筹独立验收](../../reports/COORDINATOR-R9E.md)，定位 `coordination-round9-release-accepted-v1`，产品冻结61ebbe4。发布包12项、真实重建/发货网页9项、新包再12项全部通过；不重发下方旧修复，不新增worker。下一步由用户与统筹按[联合构建计划](../JOINT-BUILD-R10.md)处理管理员窗口，worker不据此获得root/集群权限。以下为历史。

**当前仅原W1：[R9发布执行修订](R9E-W1-executable-release.md)**，review定位`coordination-round9-execution-review-v1`，产品冻结61ebbe4。成品基础12项过，实际重建/README/发货Nginx仍有错误，见[报告](../../reports/COORDINATOR-R9F.md)；不重做旧功能，不给W2/W3/W4派工、不新worker。下方均为历史。

**当前仅原W1：[R9F发布封装补齐](R9F-W1-complete-package.md)**，定位`coordination-round9-pack-review-v1`，产品冻结仍61ebbe4。实际包8过4待补，见[报告](../../reports/COORDINATOR-R9.md)；不重做binary/前端/业务，不给W2/W3/W4派工、不新增worker。原4320按TTL结束，不恢复历史演示。下方均为已交付的历史任务。

**当前：R8本轮代码修订已验收关闭，[原W1进入R9发布包准备](R9-W1-release-pack.md)**。
共同冻结`coordination-round8-code-accepted-v1`，产品`9d26f66`/报告点`1d8dbd3`，
见[验收记录](../../reports/COORDINATOR-R8B.md)。原W2/W3/W4暂不派工；不新增worker，
不重发下方已完成的修复任务。发布制品与现场真实输入未齐，尚不部署。

**当前仅原W3：[最终bundle三项收尾](R8B-W3-bundle-closure.md)**。共同定位`coordination-round8-bundle-review-v1`，产品`2a42ba9`，[本轮11/18/21全过](../../reports/COORDINATOR-R8X.md)。W1/W2指定主流程/W4暂停派工；W3仅修已有Secret证据key、早期失败旧包、Policy8099网关规则，并同步同TLS-dir说明。不新增worker或重发旧整轮任务。下方均为历史。

**当前：[执行路径定点收尾](ROUND8-EXECUTION-FIXES.md)**，共同定位`coordination-round8-execution-review-v1`、产品`4364af1`。原W1本轮四项修复通过，W4已过；只让原W2/W3继续，不重派旧三人整轮任务、不新增worker。详见[验收记录](../../reports/COORDINATOR-R8P.md)。

| worker | 当前提示词 |
| --- | --- |
| W1 | 本轮修复已验收，待最后共同ref打包，暂不派工 |
| W2 | [真正执行脚本与管理HTTP边界](R8X-W2-executable-paths.md) |
| W3 | [最终官方配置/证书/全平台引用](R8X-W3-final-contract.md) |
| W4 | 已通过，暂不派工 |

下方均为已合成的历史任务。

**当前：[实际部署产物修订](ROUND8-PACK-FIXES.md)**，定位`coordination-round8-pack-review-v1`，产品`c4ae6f5`，见[最新验收](../../reports/COORDINATOR-R8J.md)。身份/退出真实浏览器12/12及旧21/11/5已过，W4收尾；只让原W1/W2先做，原W3随后消费其本次提交合流，不新增worker。

| worker | 当前提示词 |
| --- | --- |
| W1 | [数据库/存储实际输出一致性](R8P-W1-producer-consistency.md) |
| W2 | [真实初始化/模板发布与阶段文件](R8P-W2-real-bootstrap-template.md) |
| W3 | [最后合流：实际产物/入口/TLS/回滚](R8P-W3-actual-platform-integration.md) |
| W4 | 本轮已通过，暂不派工 |

下方提示词为历史，不重发。

**当前只做[R8联合收尾](ROUND8-JOINT.md)**，定位`coordination-round8-joint-review-v1`，见[最新报告](../../reports/COORDINATOR-R8F.md)。新身份正常退出10/10、旧21/5和前端25项已过，不再派旧OIDC/回跳任务；原W1–W3补部署链与新反例，W4只修一个异常状态。下方原R8F是已合成交付的历史。

| worker | 当前完整提示词 |
| --- | --- |
| W1 | [实际数据库/存储产物与输入边界](R8J-W1-database-storage-pack.md) |
| W2 | [初始零额度/发布阶段与集群身份配置](R8J-W2-stage-deploy.md) |
| W3 | [有效准入覆盖与全平台清单](R8J-W3-platform-pack.md) |
| W4 | [仅修旧完成标记遇未知会话](R8J-W4-session-unknown.md) |

**当前只执行[R8定点修订](ROUND8-FIXES.md)**，四方初稿已合成但验收未过，见[统筹报告](../../reports/COORDINATOR-R8.md)，定位`coordination-round8-review-v1`。沿用现有四worker/工作树/分支；W2优先新身份候选，W4完整退出等W2，W1/W3并行准备最后合流。下方原R8是已交付初稿的历史任务，不重发。

| worker | 当前完整修订提示词 |
| --- | --- |
| W1 | [可渲染的新库/Home与最终产物](R8F-W1-deployable-inputs.md) |
| W2 | [OIDC-only、完整退出与阶段配置](R8F-W2-identity-config.md) |
| W3 | [最终准入bundle与回滚保护](R8F-W3-final-bundle.md) |
| W4 | [退出状态、配置边界与新后端浏览器](R8F-W4-logout-state.md) |

**运行基线已更新：[旧平台与历史演示已按用户确认退役](../../reports/COORDINATOR-LEGACY-RETIREMENT.md)。** 原服务/4190不自动重启，18卷/数据备份/源码、本机库及当前4302保留。R8开发继续，现场部署权限不扩展；旧Coder恢复须用已验证备份。

**当前准备任务：[R8真实集群隔离试点](ROUND8-CLUSTER-PILOT.md)。** 原W1/W2/W3继续产物/存储、身份配额及候选联合操作准备；用户追加原W4统一OIDC登录与完整退出，W2配合身份配置，不新增worker/分支。Coder控制台保留，首轮Coder创建、门户申请审批；新准入尚未部署，现场写入仍等用户与统筹联合执行，已过R7不返工。

| Worker | 本轮完整提示词 |
| --- | --- |
| W1 | [产物、独立持久库与新测试Home准备](R8-W1-artifacts-home.md) |
| W2 | [候选身份、角色与配额链配置](R8-W2-policy-identity.md) |
| W3 | [候选合流与逐阶段联合操作包](R8-W3-cluster-rollout.md) |
| W4 | [单一OIDC登录、退出登录与失效恢复](R8-W4-login-logout.md) |

**原[5位鉴权评估](R6F-W2-five-character-auth-evaluation.md)的关键证据已验收**，正式路线现已选定。A/B/C1/C2全部已关闭不重做；现成工具已就绪。旧109c866含生成环境，仍不得整体合入。

下方R6均为历史派工，不重发；原[R6D](ROUND6-AUTH-FINISH.md)、[R6C](ROUND6-CLOSEOUT.md)、[R6J](ROUND6-JOINT.md)、[R6F](ROUND6-FIXES.md)及下面记录仅为历史，不重发已关闭任务。现场变更由联合步骤处理。

**当前无需重发旧任务。第五轮本机集成已通过**，见 [R5J统筹报告](../../reports/COORDINATOR-R5J.md)，定位 `coordination-round5-integrated-v1`。进入[中文网页联合验收](../PORTAL-PREVIEW.md)：4190为实际API/隔离库、上游资源与Coder模拟。用户与统筹意见先集中[记录](../PORTAL-REVIEW-R5.md)，再给W4一份界面微调；现场root/集群/真实IDE仍待联合验收。以下全部为历史派工，不能自动重跑。

**当前派工：[共同链路补修](ROUND5-JOINT.md)，基线 `coordination-round5-joint-review-v1`。** 四方修订已完成，原24项全过；实际服务联调仍有已复现的资源接缝，见 [R5F报告](../../reports/COORDINATOR-R5F.md)。继续现有 worker，不新开：

| Worker | 当前任务 |
| --- | --- |
| W1 | [来源时间聚合与 CPU 量值](R5J-W1-resource-wire.md) |
| W2 | [错误/数字边界与真实 W1 联调](R5J-W2-real-integration.md) |
| W4 | [共同 LiveApi 与连接服务术语](R5J-W4-live-acceptance.md) |
| W3 | 本机修订通过，暂不返工；原生连接待现场 |

下面为历史派工，不重发旧任务。

**上一阶段派工为 [第五轮验收后修订](ROUND5-FIXES.md)，基线 `coordination-round5-review-v1`。** 四方初稿当时未通过，现已关闭原24场景；4185仍为中文演示。

| Worker | 本轮完整提示词 |
| --- | --- |
| W1 | [修资源统计/完整性/过期](R5F-W1-resources.md) |
| W2 | [修公开边界并完成生产接线](R5F-W2-api-wiring.md) |
| W3 | [修凭据隔离与原生应用语义](R5F-W3-native-access.md) |
| W4 | [修页面失效/重试/分页与中文](R5F-W4-portal-state.md) |

四人可以同时修订，统一接口与文件归属见 ROUND5-FIXES；W2 当前基线已含 W3 包，须完成生产接线，再对共同 ref 跑真实 LiveApi。root/宿主机/集群写仍留到联合验收。[第五轮原任务](ROUND5.md) 保留背景，不能继续按旧基线交未接线初稿。

下面为历史记录。第四轮四方已交付并完成统筹本机集成，见 [R4 验收报告](../../reports/COORDINATOR-R4.md)，定位标签 `coordination-round4-integrated-v1`，不重发旧任务。

**历史 [第四轮任务](ROUND4.md)，当时开发基线为 `coordination-round4-v1`。** 第三轮四方成果、统筹小修与失败证据已包含在该标签中。

| Worker | 第四轮提示词（不重发） |
| --- | --- |
| W1 | [接管后台队列与执行器，打通存储开通](R4-W1-storage-end-to-end.md) |
| W2 | [权限与资源账本证据链](R4-W2-lifecycle.md) |
| W3 | [主模板 gate 与确认释放](R4-W3-template-runtime.md) |
| W4 | [网页表达修订与真实接口](R4-W4-portal-review.md) |

可以同时写代码；用户可先验收已有 [fixture 界面](../PORTAL-PREVIEW.md)。最终联调由统筹先合成 W1/W2 producer 修订，再给 W3/W4 同一 ref；不能以旧基线或演示代替允许创建/停止流程。

worker 使用各自 worktree/分支；干净的旧 worktree 可从新标签切新分支，不覆盖旧成果。root、宿主机管理和集群写全部留到用户与统筹联合验收，见 [执行边界](../PRIVILEGED-OPERATIONS.md)。

[第一轮计划](../PLAN.md)、[第二轮任务](ROUND2.md)、[第三轮任务](ROUND3.md) 和旧提示词保留作历史。其旧职责、源码 bridge/UI overlay、HMAC、旧 Namespace 与旧 ref 不覆盖第四轮协议。
