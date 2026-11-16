# 原W2：身份正常流程关闭，补阶段激活与集群身份配置

沿用worker/w2-round6-auth-evidence，读中央ROUND8-JOINT与COORDINATOR-R8F。
新4320后端的OIDC-only/完整退出已由统筹接W4真实验证10/10，不再重做或重启它。

1. 修阶段判据：`publish:false`不能得到template_published/member_start_enabled=true；
   仅有模板/版本ID也不代表Home和准入就绪。明确初始seed（compute/workspaces等为0）
   与激活计划分离，后者核验Home Ready、Namespace/准入真实就绪和正式发布状态才执行。
   不仅在JSON/文档列顺序，却仍在前置seed写正预算。保持冻结API，使用已有可信观察/状态。
2. 删除重复main和旧二元解包，CLI与导入行为一致；已有21项拒绝行为保持。
3. 按统一PG/IdP布局输出实际集群新IdP Deployment/Service/realm-client初始化、Coder
   OIDC-only配置及预置/关联测试身份、受控模板发布/ACL程序。凭据仅引用，公开issuer/
   callback/post-logout/中文/五位策略与生产HTTPS一致。参考本机已过方法，不能只交
   Python启动器或配置true字段。最终与W1/W3的单一输入有可执行适配。
4. 在你的Policy部署目录与W3入口方案对齐实际public NetworkPolicy/Service，移除
   只放行不存在ingress-nginx的旧路径；保留8100内网/分角色凭据，跨Namespace Secret
   投影有明确生成方式。W3给最终路由要求后按同一版本合流，不修改W3负责文件。

当前logout.json是实际可用公开配置，统筹已通过W4显式静态构建消费并保留原handoff
生命周期；可保留这个明确接口，不必为通过而补造handoff字段。正式公开配置按同样字段
与可信issuer锚点交W3/W1。只做phase/部署正负例，不重跑49/32项或本机十项。
交W2-R8J.md，明确每阶段生成/消费文件；无root、集群写/真实账号/库/网关操作。
