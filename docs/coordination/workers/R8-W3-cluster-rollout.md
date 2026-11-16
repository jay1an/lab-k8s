# 原W3：最小真实集群试点的候选合流与联合执行包

沿用原W3分支/工作树，保全已完成修订，不新worker/分支。先读中央
`/home/jay1an/coder/development/docs/coordination/workers/ROUND8-CLUSTER-PILOT.md`，
R7最终验收、R4-EVIDENCE和自己已通过的R6候选/调度包。统筹只指导/合成/验收。
本轮把旧候选与已选身份路线接成具体现场步骤，不重写已过Runtime/准入规则。

1. 只读刷新目标节点/命名/缓存/网关可达性，遇需root读取配置列联合项，不索取权限。
   最新统筹只读已有3节点Ready、4张GPU allocatable、无StorageClass/validating webhook，
   没有新Policy/Runtime部署；不能将旧lab-portal/operator当本项目候选。
2. 消费W2实际身份/角色/服务配置和W1产物/数据库/卷契约，整合官方Coder、独立IdP、
   Policy、Runtime/controller/admission、Resources及已有Portal候选的最终清单。
   合入W2追加的OIDC-only和IdP精确退出回跳、W4门户登录/退出公开配置与必要路由；不把
   门户退出当成只清浏览器页面。W4负责界面，不要求你代写。最终产物等W4同ref合流。
   不使用过时native-only认证或R7 HTTP/start-dev/H2。缺digest/Secret/模板身份就拒绝渲染
   可执行计划，不用占位值凑成功；各阶段所需输入有明确获取顺序。
3. 将联合执行分成阶段：基础服务→预置两测试身份取得UUID→Namespace/零初始额度/准入/
   Home准备→可信CPU模板发布与实际创建→单卡GPU批准和使用。先CPU后GPU，不改旧平台，
   不迁移旧库/账号，不提前开放所有用户。不必先改门户创建界面或等待NAS。
4. **准入范围严格限定两个候选测试身份的受管Namespace**，例如managed-by与owner-id
   两UUID条件；明确AdmissionReview操作/子资源、failurePolicy=Fail和TLS就绪次序。
   给正向匹配新候选、负向不匹配现网/系统Namespace的离线证据，不能把失败关闭全局化。
   新用户UUID后取得时要有二阶段渲染，不得空selector先挂全群。
5. 校验每用户ResourceQuota/LimitRange、可信provisioner SA、普通Pod无API token、网络
   隔离与Home PVC的实际组合；防直接API/CLI/伪标签/改规格/多Pod绕过。参数和最终对象都
   复核，准入不重复扣账。禁止节点手绑、特权/hostPath等规则保留，不给用户kube管理员。
6. 联合验收表应有：CPU Running与跨节点候选调度；第二workspace合计超额拒绝；Basic
   未授权GPU拒绝、获批后一整卡与重复超额拒绝；无Home/跨owner/错build拒绝；Policy断连
   拒绝；Pending/Terminating保守占用、确认释放后恢复额度；重建Home保留；真实终端。
   记录Pod/namespace/配额与Policy账本三方证据，不能只看Coder build succeeded。
7. 回滚按对象白名单停候选，不删除Namespace/PVC/Home/数据库，不修改旧emptyDir、
   不关闭gate/放宽webhook绕过。DNS/TLS/网关/镜像导入等最后管理步骤单列精确命令。

交`docs/reports/W3-R8.md`、受影响清单/离线渲染校验、逐阶段JOINT-OPS与成功/拒绝/回滚
采证步骤。可并行准备但最终消费W1/W2同一集成ref；W1最后重建最终包，统筹验收后才进入
用户与统筹现场执行。不要把旧28项全部重跑当新集群接线完成，也不要现在apply/server-dry-run。
root/系统服务/NFS/配额/镜像导入/真实库/已有Keycloak/网关切流均不执行。旧平台及4190
已由统筹按用户确认退役；使用中央退役记录刷新盘点，不复活旧服务或覆盖旧卷/数据备份。
