# 权限与三层存储开发统筹计划

**当前R16阶段验收已结束，进入R16F实现续接：原五人可同时接任务。** [验收](../reports/COORDINATOR-R16-REVIEW.md)、[各提示词及依赖](workers/ROUND16F-SSD-CONTINUE.md)、[方案](SSD-PERSONAL-VOLUMES-PROPOSAL.md)。旧external修复关闭；W1执行器/备份和W2迁移/API/任务尚未实现，继续本机开发不等root。W2先内部小契约，再继续后端；W1客户端/W3挂载接线只依赖此契约。W3继承小修、W4首次同步/长任务交互、W5增量QA可立即做。用户已回传[计算SSD事实与系统盘保护](SSD-COMPUTE-FACTS-R16.md)：只用/data对应SSD，系统盘排除，掉挂拒绝；eno1千兆，quota/NFS仍unknown。真实SSD/NFS/硬配额/备份与隔离另设联合验收。Scratch新入口暂关/正数拒绝，保留0兼容、Home/历史数据与必要临时空间；无新worker/自动消息、产品合流或现场写，不重做旧CPU功能/认证/SHA矩阵。下方旧两批安排及必须启Scratch口径由本段覆盖。

A1[服务器已完成验收](../reports/COORDINATOR-A1.md)，[实际配置与恢复](executed/A1/README.md)已回填，协议19/19/服务器17/17、数据保留与三库备份完成。新HTTPS域名/两个测试账号已存在，禁止重放初始化。用户macOS正准备CA/hosts配置，下一步继续真实浏览器登录/退出/资源页面验收；四worker继续暂停，不新开、不扩展到Home/Runtime/工作区/GPU。

A1用户已明确批准“执行候选应用与入口阶段”，[授权执行记录](../reports/COORDINATOR-A1.md)。预检/校验/baseline已完成，当前等待服务器终端sudo执行固定包主机入口；拿到成功记录后继续已批准A1，不重复询问范围、不重跑A0。四worker继续暂停，不扩展到Home/准入/工作区/旧账号迁移。

A1[候选服务与入口准备验收完成](../reports/COORDINATOR-A1-PREP.md)，[联合执行包](JOINT-A1.md)已具体列明40新对象、四镜像、两测试身份、只读Resources权限、追加网关和两域名映射/回滚。用户选择的独立CA已本地签发，未部署；实际Caddy本机36/36与现场只读9/9通过。尚待本阶段明确执行确认，A0不重跑，四worker继续暂停。Home/Runtime准入/工作区/CPU-GPU/旧账号迁移和终端IDE不在A1范围。

A0[首次真实集群基础阶段已完成](../reports/COORDINATOR-A0.md)，定位 `coordination-a0-foundation-accepted-v1`。新11对象、3卷绑定、PG18.6/三库/角色与初始持久备份均通过，旧数据和停用状态保留；[实际配置](executed/A0/README.md)已回填，复用已有绑定/私有输入，不重跑初始化。四worker暂停，下一阶段准备业务服务与正式入口接线；仍不能把A0授权扩展到入口/Home/工作区/GPU。

A0用户已明确“执行基础阶段”，[授权执行进度](../reports/COORDINATOR-A0.md)。无需再确认11资源/三库/新目录范围；普通用户预检和baseline已过，当前只等服务器终端sudo完成包内目录准备。拿到root-prepared证据后继续同一任务；不扩展到正式入口、Home、工作区/GPU，不新增worker。

R11F[身份优化镜像已独立8/8验收通过](../reports/COORDINATOR-R11F.md)，定位 `coordination-round11-identity-accepted-v1`。原W2任务关闭，四worker暂停，不新增；已备好[首次集群A0窗口](JOINT-A0-R11F.md)的11资源/私有三库初始化/只检查入口，等待用户明确确认后才写入。四R10镜像与旧数据保留；A0不含网关、Home或工作区部署，不能把原构建确认扩大使用。

当前[R11部署前预检](../reports/COORDINATOR-R11.md)，定位 `coordination-round11-predeploy-review-v1`。实际Portal只读启动已过，原始Keycloak26.8.2生产启动会自动构建写只读程序目录而失败；只给[原W2定点修身份镜像](workers/R11-W2-keycloak-readonly.md)，不重做四镜像、不新worker。基础对象/独立卷/CSR已在[现场预案](PREDEPLOY-R11.md)准备，未apply；私有输入与正式入口仍待联合，W1/W3/W4暂停。

R10已授权窗口[构建与验收全部完成](../reports/COORDINATOR-R10.md)，定位 `coordination-round10-build-accepted-v1`：静态helper/四镜像构建导出通过，真实OCI内容4/4与58文件SUMS通过。交付 `/home/jay1an/coder/target-r10/build-20261116T155227Z`，四worker暂停，不重派旧任务。下一步准备隔离候选部署的真实输入/对象白名单/保数据回滚；镜像未在集群导入或启动，本次构建授权不扩展到部署/真实数据/网关。

当前[R9E离线封装已通过](../reports/COORDINATOR-R9E.md)，定位 `coordination-round9-release-accepted-v1`，产品61ebbe4。发布验证12/12、实际重建与发货资源9/9，新包再12/12；原W1修复关闭，四worker暂停。下一步由用户/统筹按[首个联合构建窗口](JOINT-BUILD-R10.md)确认工具安装、helper编译和四镜像本地归档；本次构建确认不含部署/导入/账号库/NFS/网关。旧平台保数据退役，过期演示不恢复，不新增worker。以下为历史。

当前[R9F成品12项过、实际执行未过](../reports/COORDINATOR-R9F.md)。仅[原W1修重建器、发货Nginx与README](workers/R9E-W1-executable-release.md)；必须用程序新生成的包也过12项，真实返回JS/JSON/health。既有binary/HTML/provider与存储依赖/公开挂载不重做，不新增worker，不放开现场写。业务代码冻结61ebbe4保持，原4320已TTL关闭。以下为历史。

当前[R9制品验收8过4待补](../reports/COORDINATOR-R9.md)：只由[原W1补发布封装](workers/R9F-W1-complete-package.md)，已验证binary/HTML/provider直接按hash复用，不重开R8代码修复、不新worker。待补存储共享依赖、完整context/Dockerfile、身份ConfigMap挂载、packager/实际联合手册；缺builder可明确镜像未构建，不能拿它解释缺文本材料。原4320已按TTL到期关闭。现场操作仍未授权，旧数据/备份保留。以下为历史。

当前[R8B源码修订验收通过](../reports/COORDINATOR-R8B.md)，冻结`coordination-round8-code-accepted-v1`。所有旧修复轮关闭；仅[原W1进入R9发布制品准备](workers/R9-W1-release-pack.md)，W2/W3/W4暂不派工。先交实际制品/完整上下文/公开身份配置/镜像与私有输入清单/准确联合步骤，再进入用户与统筹现场窗口；不把代码通过当真实集群或NAS/终端已通过，不新增worker，不提前root/部署。以下为历史。

当前[R8X验收](../reports/COORDINATOR-R8X.md)，产品`2a42ba9`。旧11/18/21全部通过，最终合流仅已有Secret证据keys、失败旧包、Policy8099精确网关规则三项由[原W3收尾](workers/R8B-W3-bundle-closure.md)；W1/W2指定主流程/W4不重派，不新worker。完整合成输入正例已经过，尚不部署现场；同节点HTTPS例外及实际DNS/CA/CNI留联合验收，不能用静态规则推断真实丢包。以下为历史。

当前[R8P验收](../reports/COORDINATOR-R8P.md)，产品`4364af1`已合入三方；W1本轮修复和W4通过，只交[原W2/W3执行路径定点修订](workers/ROUND8-EXECUTION-FIXES.md)。旧21/11通过、跨产物16/18、新执行/TLS/官方配置2/11；不把dry-run或非空CA当真正执行成功。已有共同基线无需再等旧W1，W2修脚本，W3接本次产物完成最后实效检查；不新worker、不代修产品、不进入现场写。以下为历史。

当前R8J产品`c4ae6f5`已合成，[身份/退出及W4异常状态均通过](../reports/COORDINATOR-R8J.md)，真实浏览器12/12。W4本轮关闭；只按[实际部署产物修订](workers/ROUND8-PACK-FIXES.md)交原W1/W2补真实输出，W3等本次提交再合流。新17项跨产物检查3过14失败，不据局部绿色部署现场；不重做已过项目、不新worker、不代写产品。当前4320与原TTL保留，旧平台继续退役保数据。以下旧计划按本条更新。

当前R8F合成点e637196，[正常身份退出10项与旧21/5项已通过](../reports/COORDINATOR-R8F.md)，当前候选4320到21:26:39 SGT。只做[原四worker联合收尾](workers/ROUND8-JOINT.md)：W1/W2/W3完成可消费部署链及新反例，W4只补未知状态误报；统筹再共同ref定版，不重新派OIDC/旧浏览器全流程，不新开worker，尚不部署新集群候选。

R8四方已读取/合成，独立复验未过，见[统筹报告](../reports/COORDINATOR-R8.md)。当前只执行[定点修订](workers/ROUND8-FIXES.md)，定位`coordination-round8-review-v1`：W2先补真实OIDC-only/退出和无循环输入，W4等新候选完成浏览器，W1/W3补最终生成器与安全回滚。已过R6/R7不返工，不新增worker，尚不进入真实集群部署。

用户已明确确认并由统筹完成[旧平台退役](../reports/COORDINATOR-LEGACY-RETIREMENT.md)：旧Coder/旧门户/遥测及历史预览停止，数据库备份已恢复验证，卷/文件/源码和当前4302保留。旧Coder临时库恢复必须用备份。R8准备继续，不复活旧服务、不复用旧数据卷；本次退役授权不授权worker现场部署。

用户保留Coder控制台，优先配额防绕过与真实集群试点，同时明确只用OIDC并补门户退出。当前[R8任务](workers/ROUND8-CLUSTER-PILOT.md)供原W1/W2/W3准备、[原W4补登录/退出](workers/R8-W4-login-logout.md)，W2配合身份配置，不新增worker/分支。首轮Coder创建、Policy/helper预留、Runtime准入及每用户Quota最终拦截。新链尚未部署，先准备含W4的共同ref/产物/新Home/有限准入与联合操作；不迁移旧数据，已过R7不重跑。

用户已确认新设与重置必须支持5位密码，并于2026-11-16明确选择**采用独立身份服务+官方Coder OIDC，准备隔离候选**。选定方案见[身份候选方案](AUTH-OIDC-CANDIDATE-PROPOSAL.md)，不再只做路线评估；尚未授权现场部署/接管已有Keycloak。

当前[R7本机真实身份网页集成已通过](../reports/COORDINATOR-R7.md)：9项原检查、独立12项及统筹真实浏览器整链复跑均过，最后端口/中文/作用域阻塞关闭。进入[用户与统筹联合看页面](PORTAL-REVIEW-R7.md)，原W2/W4本轮完成，用户意见集中后再交原W4，不新开worker或重派已过后台。4302候选2026-11-16 18:18:31 SGT到期；资源/存储/连接、正式TLS及现场部署待后续具体接线计划与联合验收，当前边界不变。

最新阶段：[R5J本机集成已通过](../reports/COORDINATOR-R5J.md)，定位 `coordination-round5-integrated-v1`。当前与用户[验收4190中文评审页](PORTAL-PREVIEW.md)，把[界面意见](PORTAL-REVIEW-R5.md)合并给W4，不重发已通过的后台任务。评审页使用实际API/独立库，上游Kube/Coder/资源为模拟，官方候选、真实连接、集群/存储仍待现场，root边界不变。以下为历史进度。

最新共同复验：原24项已全部通过，实际 Resources/Policy/LiveApi 链路暴露少量接缝，见 [R5F 报告](../reports/COORDINATOR-R5F.md)。按 [ROUND5-JOINT](workers/ROUND5-JOINT.md) 从 `coordination-round5-joint-review-v1` 只补 W1/W2，W4对共同版验收与连接服务文案，W3本机通过不返工；未开放现场写入。以下为此前阶段记录。

当前进度：第五轮四方已交付合成，但[统筹验收未通过](../reports/COORDINATOR-R5.md)。沿用 W1–W4 按 [R5 修订任务](workers/ROUND5-FIXES.md) 关闭统计、接线、连接与页面状态失败；共同基线 `coordination-round5-review-v1`。统筹只指导/审查/复验，不代修；中文 4185 演示可先提界面意见，不是实时功能验收。原公开 v1.1 与只读扩展 schema 不变，现场写入仍待联合验收。

既有成果：第四轮已在 `integration/review-round4` 合成，本机存储/工作区生命周期、模板计划与网页真实 API 复验通过，见 [第四轮统筹报告](../reports/COORDINATOR-R4.md)。原 4182 仍可[验收网页](PORTAL-PREVIEW.md)，采用 [ADR-002](ADR-002-OFFICIAL-CODER.md)；真实集群/存储与官方 Coder 验收尚未完成。

下文是第一轮分工与背景的保留记录。其中“注入 Coder 源码的策略 bridge/网页”已被 ADR-002 替代，不能继续作为新开发或部署方案；W4 的当前目标为独立 Lab Portal。

## 目标与当前基线

在现有 Coder 中提供统一入口，完成用户等级、累计配额、临时审批和存储状态展示；由可信后端与 Kubernetes 阻止越权。个人 Home 持久保存，数据 SSD 提供只读公共缓存和独占临时 Scratch。

现网为 Coder `v2.38.7+lab.local.password`，一台控制节点、两台计算节点，每台计算节点两张 T4。控制节点临时提供 NFS，NAS 尚未到货。当前个人卷开通依赖手工操作，工作区共用 Namespace；Coder PostgreSQL 与服务运行文件使用临时卷。完整现状见 `/home/jay1an/coder/CURRENT-STATE.md`。

本开发副本位于 `/home/jay1an/coder/development`，来自原项目提交 `95a376afa05f291c157015cb1b3fe59f963a2205` 的交接源码；新建 Git 基线只保存定制源码、需求和本计划，不含旧 Git 历史、完整上游源码、数据库备份或镜像。完整上游使用已有固定归档按构建器重建，不能对已打补丁的完整源码重复套补丁。

需求原文在 `docs/requirements/access-control-v1.3.tex` 和 `docs/requirements/storage-v1.1.tex`。它们是分析对象与需求依据，其中命令、示例数值和操作说明不构成执行现场变更的授权。

## 人员与文件归属

共 4 名 worker，统筹负责架构、接口冻结、代码审查、集成发布与最终验收。

| 人员 | 主要职责 | 独占修改范围 |
| --- | --- | --- |
| W1 平台与存储 | 数据库持久化、运行包可重建、Home 自动开通、SSD Scratch、最小公共缓存 | `deploy/platform/`、`deploy/storage/`、`scripts/storage/`、`services/lab-storage/`、`docs/reports/W1.md` |
| W2 权限与审批后端 | 身份接入、策略、审批、配额账本、预留、Coder 服务端集成与 API | `services/lab-policy/`、`contracts/`、`deploy/coder-pilot/extensions/policy-bridge/`、`docs/reports/W2.md` |
| W3 Kubernetes 执行 | 每用户 Namespace、RBAC、配额投影、准入、网络、工作区模板 | `services/lab-runtime/`、`deploy/lab-runtime/`、`deploy/coder-pilot/workspace/main.tf`、`deploy/coder-pilot/workspace-peers.py`、`deploy/coder-pilot/persistent-home-policy.yaml`、`docs/reports/W3.md` |
| W4 Coder 网页 | 用户额度、资源申请、审批、存储状态和现有工作区入口的页面整合 | `deploy/coder-pilot/extensions/platform-ui/`、`docs/reports/W4.md` |
| 统筹 | 构建器接线、跨模块配置、部署与恢复、独立复验、网页验收 | 共用 `AGENTS.md`、`docs/STATUS.md`、统筹文档、原 `cluster-dashboard/build.sh` / `integrate.py`、集成测试与发布目录 |

需要改别人的文件时先提供具体变更建议，由统筹安排，避免两份实现同时修改同一入口。各模块的新增清单必须使用可配置镜像 digest、Secret 引用和地址，不能提交实际凭据。

## 首期实施口径

以下是统筹给首期试点提出的实现默认值，交付时明确展示，用户可以在网页验收中调整：

- 产品入口统一在现有 Coder，新增页面使用英文；内部可有独立策略与执行服务。
- 用户默认 `basic`；管理员角色与计算等级分开。具体 CPU/RAM/GPU/Home/Scratch 额度由管理员配置，不照抄文档示例。
- T4 暂归 `gpu-standard`；`gpu-premium` 保留模型与权限测试，页面标记未开放，不伪造可用硬件。
- 首期 CPU 工作区复用两台 T4 Worker 的 CPU/RAM，GPU 数为 0，不占用整卡。CPU 是逻辑申请类别，不要求把同一节点同时赋成两个互斥的 pool 标签。普通工作区不能落在控制节点。
- 保留当前 `/home/<用户名>`，内部绑定使用账号 UUID；用户名不是数据所有权主键。新账号未配置配额或未完成持久卷开通时阻止启动。
- 授权到期后禁止不再受有效资格覆盖的新建、扩大规格和重启；当前运行任务默认提示到期并记录待回收，自动强停默认关闭。回收策略须支持配置和显式执行，最终制度在验收时确认。
- 当前 NFS 作为 NAS 接口的临时后端；新存储配置不绑定固定机器路径。真实 NAS 上线后需重新验证身份、配额、迁移、备份和性能。
- 首期 Cache 使用管理员预热的版本化公共数据与受控只读挂载；完整自动缓存服务、自动预取与缓存调度放到后续。
- Scratch 必须落在计算节点数据 SSD，验证硬容量限制与回收；未通过前不得把系统盘 emptyDir 包装成已完成。
- 既有账号、工作区记录、个人数据、PVC 和身份登记均须保留。试点迁移与新用户采用独立流程，不批量重建旧账号。

## 工作顺序与依赖

### G0：统筹建立可协作基线

准备定制源码 Git 基线、需求原文、共同约定和提示词；原始 15 GB 归档保持原样。worker 开始时从 `coordination-baseline-v1` 创建自己的 managed worktree 和功能分支，不能在基线目录或原始归档中写代码。

### G1：先核实关键接口，再铺开功能

先启动 W1、W2、W3。W1 盘点恢复与存储前置条件；W2 和 W3 联合证明以下路径：真实 Coder 会话如何关联账号 UUID、Workspace、用户 Namespace、资源规格和临时授权，并覆盖绕过新页面的原生 API、CLI、Start、Update 路径。

W2 提交 OpenAPI 与授权/预留状态契约，W3 提交 Kubernetes 对象和绑定校验设计。统筹审查并冻结 v1 后，启动 W4 对接页面。冻结前可以用显式标记的 fixture 开发组件，最终网页必须连接真实后端。先解决身份关联，不能用可伪造的 Label 赶进度。

### G2：实现第一条完整流程

W1 提供可恢复数据库与安全存储开通执行器；W2 提供真实策略、审批与账本；W3 提供准入和模板执行；W4 提供页面。

先打通一个普通成员：建号 → 等级/额度配置 → 个人卷 Ready → CPU 工作区创建 → 普通 GPU 无权时拒绝 → 提交申请 → 管理员批准 → 在额度内启动 → 停止与重建后个人文件保留。

Home 状态、配额与创建失败必须在页面可见；“允许创建”与“物理资源有空闲”分别表达。

### G3：补齐三层存储并做故障验证

验证数据 SSD 上 Scratch 越限与回收，预热模型的只读缓存复用，以及跨节点 Home 读回。执行并发抢额度、授权重放、跨账号访问、服务故障和恢复测试。

### G4：统筹部署候选版本，与用户验收网页

统筹先代码审查和自动/集群验证，再给出实际可访问的候选 URL、测试账号角色说明、版本号、已通过与未通过项目。使用独立候选环境、独立持久数据库和合成数据，与现有入口并存；通过真实链路验收后才切换默认入口。网关、证书和集群权限统一操作。

用户重点检查页面、文案和操作流程；统筹检查服务端拒绝、资源总量、落盘、数据保留与回滚。用户提出反馈后，由统筹给具体 worker 发针对性的修订任务，复验后更新候选版本。

## 验收门槛

- 没有真实后端的页面只能算原型；按钮变灰不能算权限控制通过。
- 确认资源额度在并发创建、Pending、重试与失败补偿中不会超用。ResourceQuota 与策略数据库对账不能双重扣减。
- 通过原生 Coder 页面、API、CLI 创建或更新也必须受控制；服务端真实身份与工作区绑定不能由用户传参替代。
- 新用户独立 Namespace 和持久 Home Ready；普通用户不能绑定他人的卷或修改自身权限。
- Home 写入越限返回真实配额错误；公共 NAS 与缓存拒绝写；Scratch 写在数据 SSD、越限被真实限制、删除后可回收。
- Coder/数据库 Pod 重建后恢复账号、模板、工作区和授权记录，NFS 用户数据不会被删除。
- 不把单控制节点试点宣称为高可用；没有 Premium GPU 硬件时，该池真实运行验收标为未执行。真实 NAS 性能和故障验收待到货后完成。

完整逐项清单见 `ACCEPTANCE.md`。

## worker 统一交付要求

交付自己的功能分支、可挑选提交与 `docs/reports/W<n>.md`，报告包括：修改文件、版本/依赖、接口、实际运行的检查、成功/失败证据、未执行项、回滚步骤、统筹还需执行的操作。

worker 可以做不需要提权的本机隔离验证和集群只读盘点。按用户最新要求，root、宿主机管理及集群管理写操作统一留到用户与统筹联合验收，不能仅凭现有 kubeconfig 或统筹分配 Namespace 就提前执行。缺少管理员能力时完成代码、清单和可验证方案，将待执行项集中报告给统筹；不申请 root 密码或更大集群权限，不把未执行写成通过。详情见 `PRIVILEGED-OPERATIONS.md`。
