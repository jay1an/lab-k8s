# W2：官方鉴权兼容、可信配置与迁移核验

先读 `/home/jay1an/coder/development/docs/coordination/workers/ROUND6.md` 与候选准备报告，从 **`coordination-round6-v1`** 使用`worker/w2-round6`。范围 `services/lab-policy/`排除`internal/coderaccess/`、新增`deploy/candidate-config/`及`docs/reports/W2-R6.md`；不新开worker/代理，统筹指导/验收。

1. 核对固定官方v2.38.7的真实鉴权/API，不使用源码bridge。先复用W1盘点的官方产物，本地参考源码`/home/jay1an/coder/development/target/review-round1/coder/`只读，区别其中旧补丁。允许独立回环coderd/PG、合成账号测试，不创建真实集群对象或暴露宿主终端。
2. 逐项交兼容矩阵与证据：用户名登录、免真实邮箱创建账号、既有5位密码登录、新建/重置5位密码、官方Cookie验证与回跳、服务账号只读API、用户状态/平台admin分离、保留账号/工作区/模板/构建UUID。原系统规则不能悄悄改成邮箱必填/8位或重建账号；有不兼容就交准确官方返回、已测试的无fork适配方案与影响，未解决项保持阻塞，不通过修改上游或放宽鉴权蒙混。
3. 现场另有`lab-portal`/Keycloak/控制服务。只读确认公开端点/配置引用可辅助研究，但不读Secret、不改realm/client、不将其账号/role自动映射成Lab Admin，也不擅自接管该数据库。复用与否须独立具体方案，不能因Keycloak存在就认为迁移完成。
4. 交严格候选配置校验/渲染入口：内部Coder API、公开origin/显式端口、app wildcard、精确AllowedOrigins、Policy/Resources角色凭据Secret引用、provisioner helper私有参数、pool/模板映射及首次平台管理员UUID。拒绝REPLACE、示例000...模板、测试角色token/回调、缺配置、跨namespace错地址；只允许已核验不可变UUID，不信任自报角色/标签。
5. DB恢复核验与W1对接：除行数外比较不可变ID、关联/绑定、模板映射、授予/预留/账本状态；合成数据可在隔离库演练，真实dump/恢复留联合验收。不同Coder/Policy数据库独立，不能给新候选原ID绑定错误Home或把现网旧workspace自动纳入执行。
6. 修订`services/lab-policy/deploy/README.md`中的旧`LAB_POLICY_BRIDGE_SECRET`等步骤和“移除URL关闭gate”的回滚。当前是官方API+helper+Runtime最终准入，故障保守拒绝新建/扩大，stop/delete与确认释放保持；回滚保留审计/Home/数据，不以fail-open恢复。

用生产构造器和真实官方回环服务验证Cookie/CSRF/Origin/失效/跨用户/应用URL，而不只fake `/users/me`。不能运行时如实列原因及待验收项，仍完成配置和方案。公共v1.1/v1.2与Runtime/Storage协议不改；原R4/R5测试只按改动运行必要回归。

交`W2-R6.md`、兼容矩阵、配置/种子/迁移核验工具、Secret键引用表、精确ref与真实/模拟边界。W1供产物/DB包、W3供候选端点、W4消费登录交接/公开origin；缺对方输入先交可独立检查成果，统筹合成后补共同验证。root、现场DB、集群、网关、账号系统写入均不执行。
