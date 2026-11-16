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
当前只交计划和可执行程序，不伪称真实集群通过。W3整合、W4登录/退出合流后同一ref再定产物。
root、server dry-run、真实库、已有Keycloak、网关/DNS/TLS、NFS/配额、导入/切流均不做。

## 用户追加：只用OIDC及完整退出（与原W4配合）

这是上述R8任务的增量，不替代已在做的身份/配额配置。W4提示词为中央
`docs/coordination/workers/R8-W4-login-logout.md`；W4只改门户/自己的预览，你负责以下输入。

1. 最终候选显式禁用Coder密码认证和GitHub登录，并用官方OIDC sign-in text显示
   “实验室账号登录”。核对默认GitHub provider与继承/自定义GitHub配置，不能仅隐藏按钮；
   实测`/api/v2/users/authmethods`仅OIDC启用，直接`/login`不出现三选一，普通账号不能
   通过密码/GitHub入口登录。OIDC未知注册仍关闭，Lab管理员不因此获得Coder owner。
2. 官方v2.38.7实际`loginRequest`在`DisablePasswordAuth`开启时拒绝密码认证，不能只信
   deployment.go中过时的owner例外说明。先完成私有初始化/最小服务凭据和OIDC管理恢复
   方案，再启最终配置；必要时只在新隔离run做两阶段重启。不得因初始化依赖永久保留
   普通Email入口，也不能关闭后才发现启动器无法建测试账号。最终运行状态必须实测。
3. 给W4非敏感issuer、实际client_id、官方end_session_endpoint与精确退出回跳契约。
   Keycloak client登记唯一允许的退出页（例如public_origin下的`/lab/signed-out`），
   不用通配外部地址；仅修改本次新realm/client，不动已有Keycloak。优先支持官方
   `client_id`+`post_logout_redirect_uri`浏览器退出及必要中文确认，不暴露secret/token。
   IdP logout不会自动撤Coder会话，沿用已验事实；门户须先调用官方Coder logout。
4. 在自己的新隔离候选实测最终OIDC-only与退出配置、五位登录/相同UUID，给W4活handoff、
   公开字段schema/精确来源和私有fixtures位置。新增字段要严格校验并交W3生产输入，
   不能把敏感fixtures当公开配置；W4浏览器验证完成之前不称完整退出通过。

把增量结果并入`W2-R8.md`，与W4共用同一最终后端ref；不重跑旧49/32项。
用户正在看的旧4302候选不原地改/重启，若已到期也不复用旧handoff宣称就绪。
