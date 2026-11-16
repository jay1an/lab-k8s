# 原 W3：消费本次 producer，修最终路由/TLS/校验/回滚

你是 W3，沿用 `/home/jay1an/coder/worktrees/w3-round6-joint` 与现有分支。
中央 development 定位 coordination-round8-pack-review-v1、产品 c4ae6f5；先读
ROUND8-PACK-FIXES.md、COORDINATOR-R8J.md。scope/三webhook语义/两binding已过，不改 Go
规则、不重跑全套。W4已通过，不重派前端任务。

**最后验收必须等 W1/W2 的 R8P 实物提交后合流并记录具体 ref。** 可先做自己校验/路由，
但不能继续只消费 R8 初稿，或用全 stub 交“平台准备完成”。目录仅 deploy/coder-candidate/、
deploy/lab-runtime/、必要模板源码；在自己 platform overlay 处理跨方覆盖，不抢改其他目录。

1. sources/CLI 接到真实 W1/W2 显式输出与 W4发布源，含各阶段所需资源及 hash/ref。
   当前三个来源路径错误/未实现，所需 kind 的 skipped 未用、检查使用累计集合。逐组件
   校验 kind/名称/namespace，再全局检查重复/引用/阶段；image 所有 container/initContainer
   都须合法固定摘要和对应来源，不能只查 coder 的 @sha256: 子串。缺真实输入先写 blocked
   PLAN、非零、不留 apply 文件；解析/参数/阶段校验失败同样清掉本次目标，防旧绿包残留。
   --review-layout 如需存在必须明确仅计划，不能输出可部署同名文件。
2. 把 W2 OIDC-only patch、Secret refs 真正合入最终 Coder；固定正式issuer、唯一origin、
   精确callback/退出，密码/GitHub/signup关闭。DB Namespace/selector 改为新的 lab-candidate-r8
   实际服务，放通必要 IdP TLS/DNS而不泛开 egress。NodePort/Policy/IdP/Portal 网络覆盖
   真正进入最终对象；不能报告写30081/30083，最终 Service 仍 ClusterIP。
3. 最终准入消费同次 serving TLS/CA。当前成功输出的3个caBundle全空；把同一证书输入送入
   render-pilot/平台阶段C，与Secret、SAN/CA/服务名匹配；缺失/错配拒绝可执行包。继续核对
   两真实UUID范围和固定规则，不能先 apply 无范围base再覆盖。命名空间先于Secret，Secret
   先于Deployment，Ready门槛有实际命令；基础阶段不依赖尚无的UUID、模板或RO token。
4. 在 **coder-candidate.lab.internal 同一站点**以明确优先级分流 /lab/→Portal、精确
   /api/v2/lab/platform 前缀→Policy、其余官方请求→Coder，apps保持WebSocket/Cookie。
   移除另一个lab-candidate origin。IdP仅新realm必要路径：discovery、协议、登录动作与
   /resources；当前 discovery 403、master OIDC200 已用用户态Caddy复现，必须反转为正确
   正负对照。/admin及其它realm拒绝。真实 Service/NodePort与host来源NetworkPolicy一并
   生成；与W2对齐输入，禁止只交没人消费的patch。防NodePort直连绕过管理白名单的具体
   约束/验证/联合防火墙步骤需完整，不能误以为“不暴露9000”就保护了8080上的/admin。
5. 修回滚：Runtime `--mode=all` 同时承担webhook和释放观察，不能先scale0再称保持准入在线、
   还等它回报released。冻结Coder/实际provisioner，正确Pod selector并等待退出，保留
   Runtime/Policy提供保护与真实观察；按owner停工作负载、等待释放后才停观察者。完全拆
   准入另列无创建者/无负载门槛，不用Events无重试当“无在途请求”的充分证明。
6. 真实新PG→初始化管理身份/secret→IdP/Coder→两UUID→准入/Namespace/Home→发布→激活的
   每步生成命令/消费对象/就绪证据列实，不靠操作者临时拼缺项。保留尚需镜像构建/导入、
   现场registry/TLS/DNS等真输入为blocked清单。若无镜像权限可交完整离线准备包，不可伪造
   生产绿色；统筹最后冻结ref给W1打包。

运行中央 scripts/review/r8j-platform-probes.py 的相关反例（接口改变给统筹准确适配），
另用实际W1/W2产物做一次最终合流。记录各component自己的object count/文件/sha，不用
累计39对象冒充每组件数。阶段A无身份应能准备；缺镜像应明确blocked；提供合成外部输入
的正对照须标注合成，不能替代真实来源校验。Caddy可用现有用户态binary与临时回环上游
跑路由，不碰host服务。旧11/21范围判据保持，可用同次临时TLS更新测试调用，不放宽要求。
交 W3-R8P.md、提交及最终每阶段文件映射。仍无root/sudo、集群写/server dry-run、真实
账号/库/NFS、导入、DNS/正式TLS/网关变更。旧服务不恢复、数据保留、当前4320不动。
完成后由用户通知统筹，不自动发其他会话消息。
