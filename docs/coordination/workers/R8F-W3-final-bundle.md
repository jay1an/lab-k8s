# 原W3：一份实际可校验的准入部署包与回滚保护

继续`worker/w3-round6-joint`，先读中央ROUND8-FIXES与COORDINATOR-R8，不新worker/分支。
只改自己的部署/脚本/报告，Runtime规则没变就不重跑其Go整套。

1. render-pilot恰好接受两个不同的规范v4实际owner UUID，拒绝无/一/三/重复/非法身份；
   从W2已验证身份阶段输入消费，不把任意caller列表或全零UUID当现场已授权身份。
2. 生成一份最终实际bundle，按kind/name替换基础kustomize中的webhook/VAP/binding；
   明确基础服务与准入生效阶段，避免先apply未限owner的原base再覆盖scoped文件。
   最终校验检查3个webhook、2个VAP及对应binding的精确集合、名称、同一两UUID In、
   managed-by和failurePolicy=Fail。Exists/NotIn、空策略、少/多/错owner对象均拒绝。
   校验对象就是实际待apply文件，不能只审另一个旁路示例。
3. 结合W1持久库/运行包/卷和W2 IdP/Policy配置、W4公开退出配置，交能离线渲染的候选
   生成器/清单。基础阶段不得要求尚未产生的身份/模板；后续确有依赖时拒绝推进。缺
   digest/证书/Secret值明确阻塞，不用合成值让deployable=true，也不把“未apply”当代码缺陷。
4. 按真实入口设计网络/路由：当前无ingress-nginx，不能保留只允许该Namespace访问Policy
   public端口却让host Caddy去访问。给Portal/Coder/Policy公开路由、退出页/POST logout、
   IdP、app通配/WebSocket的准确方案和只读/离线验证。8100与IdP管理面不向浏览器公开。
   DNS/TLS/Caddy正式修改仍仅交operator最后步骤。
5. 改联合执行与回滚：先冻结候选Coder/provisioner等创建者，核对受管Pod/账本状态并保
   数据，保持准入失败关闭；不能先删webhook/VAP/Runtime再留Coder可创建窗口。对象用
   精确名称/UID与阶段白名单，保留Namespace/PVC/Home/数据库/恢复材料，不盲删整目录。
6. 改“Coder UUID须等于IdP sub”的错误要求；以官方OIDC映射关联两者，Home/Namespace/
   配额主键始终Coder UUID。零初始配额与预算启用次序和W2一致，模板开放前Home和准入
   均就绪。只把实际全部LIST/释放证据算退账，不因停请求或未知状态提前释放。

用中央输入探针中W3反例复现；补统一bundle的缺失/错选器/未限owner/回滚顺序反例。
给完整stage计划与待管理员步骤，更新现场基线：旧平台/4190已经退役、数据卷保留，不自动
复活。交`W3-R8F.md`、消费W1/W2/W4版本与文件清单；最终等统筹共同ref后定版。
root、任何集群写/server dry-run、NFS/配额、导入、真实库/账号、网关切流不执行。
