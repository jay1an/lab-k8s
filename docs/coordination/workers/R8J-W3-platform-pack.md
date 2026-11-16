# 原W3：补有效准入覆盖与真正的平台合流清单

沿用worker/w3-round6-joint，读中央ROUND8-JOINT与COORDINATOR-R8F。
已有两UUID数量/范围与空VAP等旧反例已过，不返工Runtime Go规则。

1. validator核对binding精确名称且一对一覆盖pod/workload策略；两个binding都指向pod
   必须失败。冻结3个webhook的API组/资源/操作/服务端点语义，不能只看rules非空；
   将resources改成configmaps必须失败。内置自检与外部validator一致，实际apply文件
   是同一个文件，适配中央r8f-readiness-probes中的两反例。
2. 不再只补Runtime局部bundle：消费W1实际PG/卷与W2 IdP/Policy/Coder/阶段输入、W4
   公共退出配置，形成**分阶段全平台文件清单和实际渲染器**。缺对象/引用/私有输入
   明确阻断，不让操作者按README临时造。Runtime TLS Secret需在Deployment之前准备，
   A阶段Ready门槛不能依赖到C阶段才创建的Secret，身份未知不妨碍基础文件准备。
3. 按统一NodePort/入口方案交实际Service/NetworkPolicy和Caddy路由片段/最后命令，
   包含IdP公开issuer路由，/lab到Portal、Lab公开API到Policy、官方logout到Coder，
   WebSocket/Cookie保持；防直连NodePort绕过IdP管理路径白名单。内部8100/管理面不公开。
   Policy目录的改动建议交W2，别只在你的报告写host放通而实际文件仍是ingress-nginx。
4. 默认回滚保留准入保护与数据：先冻候选Coder/外部provisioner，等待其Pod退出并检查
   受管工作负载控制器；需要停计算时按可信owner白名单处理并观察释放，再停相关服务。
   不因scale命令返回就立即删webhook/VAP（ReplicaSet等仍可能创建Pod）。如另需完全
   拆准入，须另列严格无创建者/无受管负载/权限收回的前置证明，不能作为默认回滚快捷键。

只跑受影响bundle/引用/阶段/回滚反例，无需Go整套。交W3-R8J.md，写明确消费各方ref，
候选基础/身份/Home/准入/模板/额度激活的操作员执行顺序和阻塞项。root、apply/server
dry-run、真实库/账号、NFS/配额、导入、DNS/TLS/网关写均留联合验收。
