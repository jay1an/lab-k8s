# R8联合收尾：身份正常流程已过，补实际部署链与精确反例

中央定位`coordination-round8-joint-review-v1`，产品点e637196。先读中央
`/home/jay1an/coder/development/docs/reports/COORDINATOR-R8F.md`。
旧21项、退出配置5项、前端25项和真实正常身份退出10项已通过，不重做这些旧任务。
W4仅剩一个异常状态；W1/W2/W3补部署消费链与本轮新反例，不用报告互相推缺项。
沿用原四worker/工作树/现有分支，统筹只指导/合流/验收，不新worker或自动跨会话消息。

当前完整提示词：R8J-W1-database-storage-pack.md、R8J-W2-stage-deploy.md、
R8J-W3-platform-pack.md、R8J-W4-session-unknown.md。分别交W1/W2/W3/W4-R8J.md。

## 收尾统一布局（只准备，未部署）

- 保持现有Coder/Policy/Runtime/Resources/Portal候选Namespace与接口命名。
- 新PG独立Namespace用W1现有`lab-candidate-r8`，Service `postgres:5432`；三库/角色
  沿用W1明确的`*_candidate_r8`输入；数据/备份PVC为candidate-pg-data/candidate-pg-backups，
  Retain。计划主机目录`/data/lab-candidate-r8/{postgres,postgres-backups}`，现场必须先查
  实际归属/挂载/冲突，存在不符即停止；不接旧卷。W1补真实清单，W2引用同一服务和角色。
- 新IdP Namespace `lab-idp-candidate`，Keycloak Service `keycloak`，公开issuer仍为
  `https://idp-candidate.lab.internal/realms/lab-candidate`。W2补官方启动/新realm/client配置，
  W3消费；不复用旧realm，不把本机H2/HTTP模式写成正式持久化。
- W3统一最终入口/公开配置：若沿用NodePort方案，候选Coder/Portal/Policy-public/IdP
  可分别计划30080/30081/30082/30083；先查占用。实际Service/NetworkPolicy、Caddy路径
  白名单与必要防火墙约束一起交，防止绕过网关直接访问IdP管理路径；内部8100不公开。
  这是待执行方案，没做系统/网络写入。TLS/CA和宿主步骤仍需联合窗口，但材料先完成。
- 初始compute预算为0，Home/准入就绪后才单独激活。模板存在ID不等于已发布。
  未知实际UUID/UID/证书/digest时生成明确blocked计划，不混入假值声称可执行。

W1可先补库/Home生成器和核心镜像构建材料；W2先提供统一phase输入与IdP/Coder配置；
W3合流实际清单，W4只修一项状态。统筹再冻结最终共同ref，W1最后按相关hash复用/打包，
不是每人先等所有镜像就拒绝准备第一阶段。缺构建权限交准确最后步骤，勿拿文件SHA当OCI摘要。

本轮**不新增现场操作授权**：root、集群写/server dry-run、真实账号/库、NFS/配额、镜像
导入、DNS/TLS/网关切流一律不做。旧平台/4190已退役，保留数据不得覆盖；原4302已到期，
当前4320保留到原TTL。不要原地改当前新候选或关闭其进程。
