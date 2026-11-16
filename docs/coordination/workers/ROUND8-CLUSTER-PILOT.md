# R8准备：保留Coder界面，进入真实集群隔离试点的部署接线

本轮初稿已由原四worker交付并合成；统筹验收未通过，当前仅执行
[ROUND8-FIXES.md](ROUND8-FIXES.md)及对应R8F提示词。下方保留原范围，不重派整轮。

**现场基线更新：用户随后明确确认旧平台退役，统筹已执行完成。** 先读中央
`docs/reports/COORDINATOR-LEGACY-RETIREMENT.md`：旧Coder/旧门户/遥测及历史演示已停止，
18卷、备份、源码、本机库及当前4302保留；旧库已备份恢复验证，旧Coder原临时Pod因统筹
校验目录超限被重建，恢复旧版须用备份。不要自动scale旧服务或覆盖旧卷。下文此前运行
盘点为历史，worker继续仅准备新候选；这次统筹退役不授权worker部署/删数据/root。

2026-11-16（新加坡）。用户要求Coder暂保持现状，询问创建入口、配额防绕过与何时接入真实
集群。本轮沿用原W1/W2/W3准备最小试点操作包，追加原W4统一OIDC登录与退出；不新增
worker/分支，不做门户接管Coder/内嵌终端，不重跑已过R6/R7。**只准备，未执行或授权现场写入。**

先读中央`docs/coordination/PRIVILEGED-OPERATIONS.md`、`docs/reports/COORDINATOR-R7.md`、
`contracts/R4-EVIDENCE.md`及各自R8提示词。统筹指导/集成/验收，worker实现各自部分。
原准备起点`coordination-round8-pilot-prep-v1`，登录/退出增量见`coordination-round8-login-logout-v1`；
供只读参考，保全原分支与修改，不reset丢工作。
最终产物用统筹合成后的同一source_ref，不能各方各用旧包互相声称闭环。

## 当前事实和创建入口

R7已经通过真实IdP/Coder/Policy/Portal身份链，但无真实Agent/计算Pod；门户只有申请审批和
workspace/连接读取接口，没有新增workspace创建API。首轮继续在官方Coder选择批准模板
创建workspace，由Terraform向Kubernetes创建工作负载，不要求先开发门户创建按钮。

无论Coder UI/API/CLI，创建都必须经过同一受控模板/helper和最终Kubernetes防线：

1. 可信Coder UUID/owner/template/version/build/spec→Policy检查Home、权限、总额度和Grant；
   原子/幂等预留，生成可信binding；用户自报标签和规格不是授权。
2. Runtime投影每用户Namespace的ResourceQuota/LimitRange/RBAC/NetworkPolicy，准入复核
   真实工作负载、来源SA和binding。无绑定、超额、错owner/模板/GPU池或Policy不可用都拒绝。
3. 运行与预留合并核算，不按单个workspace各给完整额度；停止请求提交不提前退账，
   Pending/Running/Terminating及失败补偿按已有真实观察/释放契约处理。GPU按整卡占用。

2026-11-16统筹只读现场：3节点Ready，lab-t4-01/02各报告2张GPU可分配（不是4张保证空闲）；
旧lab-coder-pilot和另一套lab-portal仍运行；未见本项目Policy/Runtime部署，
ValidatingWebhookConfiguration列表为空、StorageClass列表为空。新配额链尚未在现场生效。
不得据本机通过将现网说成已受新策略保护。

## 最小试点范围与顺序

- 全新合成测试账号/IdP realm/client、独立候选数据库和个人卷；不迁移旧账号、旧库或Home。
- 复用R6候选命名/公开origin，新增身份服务候选与现有lab-portal/Keycloak隔离；名字已存在
  先盘点归属并停止，不覆盖。R7本机4302候选不改接真实库。
- 分阶段：基础服务→预置两测试身份并取得实际UUID→限这两UUID的Namespace/准入/配额/
  Home准备→发布CPU受控模板→CPU创建/拒绝/停止释放→再批准一张T4测试。
- CPU/GPU限额、测试Home容量由显式输入决定，示例不是已批准现场数值；Scratch继续关闭。
- NAS未到货可用已核验的临时NFS，但必须新测试目录、实际硬限额和Retain PV/PVC，
  不能把PVC容量或创建目录当作NFS硬配额已生效。StorageClass为空时不能假定动态供给可用。
- 准入选择范围仅候选测试身份的受管Namespace（例如owner-id In 两实际UUID），不把
  failurePolicy=Fail的webhook无差别挂到全群。基础设施、旧用户和旧平台不在匹配范围。
- 首轮不升级Kubernetes/数据库/provider，也不改旧Coder/PG的emptyDir或重启它们。

## 四方职责与合流

| worker | 当前准备任务 | 依赖 |
| --- | --- | --- |
| 原W1 | R8-W1-artifacts-home.md：可执行产物/镜像来源、独立持久库与新测试Home操作包 | 可先盘点；最终打包等共同ref冻结 |
| 原W2 | R8-W2-policy-identity.md：身份/配额/模板绑定，追加OIDC-only和IdP退出配置 | 可与其他worker并行准备，给明确输入契约 |
| 原W3 | R8-W3-cluster-rollout.md：整合候选清单、准入范围和逐阶段联合执行/回滚方案 | 消费W1/W2最终输入，统筹合流后定版 |
| 原W4 | R8-W4-login-logout.md：中文单一OIDC入口、完整退出与失效恢复 | 界面可并行，真实浏览器等W2新后端及活handoff |

用户追问后追加W4：保留Coder控制台不等于保留多种日常登录或省略退出。两项是本轮范围，
不是门户接管Coder功能。W2补认证/退出输入，W3接最终公开配置/固定回跳；W1待W4合流后打包。
不增加冻结公共接口。W1/W3已开始的准备继续，不因该增量返工不受影响部分。
产物/私有配置仅忽略target，源码及报告入Git。缺镜像构建/导入条件时交精确最后操作步骤，
不编造digest、不借宿主socket/特权容器；不要把已通过功能重新拆成一轮无关大测试。

## 进入现场执行的门槛

联合操作包必须有：真实产物hash/digest与输入来源、各阶段精确对象/执行顺序、测试UUID
产生和传递方式、存储身份/硬配额确认、有限准入匹配、TLS/网络、成功与拒绝判据、保数据回滚。
不能拿旧R6配置中的空image digest、合成template UUID或旧native密码方案当最终配置。
采用独立IdP+官方OIDC及五位密码、稳定UUID，生产TLS配置不能照搬R7的HTTP/start-dev/H2。

验收至少包含：Coder UI创建CPU；API/CLI请求超额及改参数被拒；Basic未获批GPU被拒；
批准后仅一整卡且重复申请不能超总额；跨owner/伪造binding/无Home被拒；Policy不可用拒绝；
Pending和Running停止后准确释放；重建Home数据保留；终端实际连通。之后再扩展Jupyter/
VSCode/SSH，不把首个CPU Pod Running当成整个平台完成。

worker不做sudo/root、任何集群写/server dry-run、系统服务/证书/NFS/配额/镜像导入、真实
账号库恢复、网关/DNS/TLS或切流。统筹先验收准备包，再按用户原要求与用户共同执行现场步骤。
