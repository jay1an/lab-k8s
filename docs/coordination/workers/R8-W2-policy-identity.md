# 原W2：集群候选身份与配额链配置整合

继续原`worker/w2-round6-auth-evidence`及已完成修改，不新worker/分支。先读中央
`/home/jay1an/coder/development/docs/coordination/workers/ROUND8-CLUSTER-PILOT.md`，
以及R7最终验收、R4-EVIDENCE和旧R6候选配置。保留已过OIDC/五位密码/账本逻辑，
本轮只补真实集群候选所需配置和受影响验证，不重跑32/49项或修改上游Coder。

1. 将已选IdP+官方OIDC接入候选配置输入，不再只提供HTTP Python启动器。交独立IdP
   realm/client/issuer、精确Coder callback、TLS、持久库、中文/五位策略和禁止未知自注册
   的输入契约给W3/W1。已有lab-portal/Keycloak不复用；不迁移真实旧账号，不搬R7 H2。
2. 普通用户为Coder普通成员，只使用批准模板，不能上传/改模板、获得provisioner凭据或
   Kubernetes管理权限；Lab管理员与Coder owner分离。列默认角色/模板ACL的实际配置，
   验证普通成员创建自己的workspace可以，但编辑模板/冒充owner不行。管理写凭据单独
   保护，读凭据仍最小scope，不把合成owner正对照当生产服务权限方案。
3. 门户本轮保持申请审批/读取，首轮从Coder创建，UI/API/CLI都走受控模板helper。给出
   实际template/version/build/owner如何登记与白名单校验；不能把review中的示例UUID
   写成部署值。创建失败/Pending/Running/停止释放沿用现账本，多个workspace合计额度，
   不让一个用户重复领取整份预算。GPU标准/高性能为权限标签，不把利用率0当未占卡。
4. 给两个全新测试身份的预置/UUID输出及Policy bootstrap/额度/Grant输入方案。阶段A先
   起基础服务，拿到实际UUID后再给W3受管Namespace选择范围、给W1 Home注册；没有真实
   绑定和Home Ready就不发布可启动模板。不从门户/用户请求信任namespace或home路径。
5. 审查最终部署配置：Coder API/service/provisioner角色token、跨Namespace Secret投影、
   公开/内部listener、AllowedOrigins、Sources和发布版本一致；清掉旧native-only方案和
   未声明envFrom依赖，IdP普通用户只走已选链，未使用的自注册渠道保持关闭。
   生产配置不设不存在的https别名，不把内部接口暴露给门户。

交`docs/reports/W2-R8.md`、负责目录内的配置/seed与校验脚本、明确给W1/W3的输入，
不改变冻结v1.1/v1.2；需扩展部署schema先列差异供统筹合流，不各写不同草案。
用独立合成账号/随机库与离线渲染做必要验证，不读已有账号/Secret，不执行真实建号/集群写。
最终联合验收要测Coder UI及直接API/CLI超额/错身份/无Home/未获批GPU/服务不可用的拒绝，
当前只交计划和可执行程序，不伪称真实集群通过。W3整合后同一ref再定最终产物，W4本轮闲置。
root、server dry-run、真实库、已有Keycloak、网关/DNS/TLS、NFS/配额、导入/切流均不做。
