# 原 W2：完成真实初始化/模板发布和阶段文件收尾

你是 W2，沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 与现有分支。
中央 development 定位 coordination-round8-pack-review-v1、产品 c4ae6f5；先读
ROUND8-PACK-FIXES.md、COORDINATOR-R8J.md。五位 OIDC、正常退出及 W4 新异常状态均已
真实通过，**不重启/覆盖/重造当前4320候选**，不重跑49/32或旧全矩阵。
负责 services/lab-policy/、deploy/candidate-config/、自己的身份脚本；不改 W3 模板源码。

本轮必须修实物，不能只改报告：

1. 同一 --render 目录 ready→pending/publish:false 时移除旧 activation_budget.sql 或拒绝
   覆盖并不残留可执行半包；初始 seed 保持零预算。保留 Home/准入/Namespace/实际发布证据
   门槛。检查失败也不能把前次 ready 输出留作本次成功结果。
2. publish_template.py 目前真正上传的 tar 只有两行 terraform_data，helper 只是字符串。
   改为发布已有 `deploy/coder-pilot/workspace/main.tf` 及必要依赖的受控工作区模板，指定
   源码/hash/参数，使用真正 helper 外部调用、namespace/owner/build/reservation 绑定。
   不可删 gate 或临时交空模板。官方上传/导入/发布、poll succeeded、回读实际 template/
   version、记录绑定和成员不可编辑的正负对照完整；验证必须执行，不能提供 member token
   才“可选检查”。若官方版本有已确认的结构化 RBAC HTTP500差异，精确分类并验证无写入，
   不改上游、不靠正文包含。OIDC-only 普通成员不获得 owner/ALL/provisioner 凭据。
3. 交从零启动新 IdP 到两名账号可 OIDC 的真实初始化程序：realm-client 配置真正 import
   或管理 API 应用；client secret 同时产生/投影到两端（只私有文件/Secret refs）；Keycloak
   用户/verified email/五位密码与 Coder login_type=oidc 行使用同一候选输入，不能硬编码
   member/labadmin 与 r8-member/r8-admin 错位。当前脚本只 POST Coder，没有设 IdP 密码。
   不打印/提交密钥。先明确初始化管理 token、精确 RO token 如何取得，再打开公开 OIDC-only
   入口，避免“先有不可取得的 token 才能启动基础服务”的循环；保留无公开弱密码管理口。
4. 验证 Keycloak 生产 start + PostgreSQL + readOnlyRootFilesystem 的实际可写目录、探针与
   import 行为，可用本机隔离资源，无真实集群/库。不拿本机 start-dev/H2 代替；没有 OCI
   构建条件则输出准确容器命令/阻塞项。管理 HTTP 客户端限制精确来源/逐跳 redirect，
   不让携带 owner/Admin token 的 urllib 默认跳转跨 origin；复用已验证边界。
5. 实际导出 policy.yaml/idp.yaml/coder-oidc-only.patch.yaml、公开身份退出配置及 required
   Secrets 清单/namespace/key/初始化顺序，给 W3 显式 outdir 与文件/hash 映射。公开配置
   沿用 W4 已支持的 issuer/client/end_session_endpoint/post_logout_redirect_uri 接口。
   W1 PG 地址统一 postgres.lab-candidate-r8.svc.cluster.local，独立角色；真正应用 OIDC-only
   配置由 W3 合入最终清单。Policy 精确 RO scopes、分角色 token/跨 namespace 投影保留。
6. Policy/IdP NetworkPolicy 与共同 host Caddy/NodePort 来源方案相符，不能只放行不存在
   的 lab-gateway-candidate；8099 public 与8100 internal分离。W3 给出具体网络输入后消费
   同一值；未决定来源明确 blocked，不允许任意 CIDR。IdP 管理路由不经公开入口。

复验重点是阶段降级残留、真正 tar 内容/真实导入绑定、从零身份初始化、最终配置引用。
中央新反例可读 scripts/review/r8j-platform-probes.py 与 platform-66c654f7 证据；允许本机
synthetic API 检查上传 tar，但它只证明协议，不能冒充真实模板/角色验收。
交 W2-R8P.md、提交和 W3 可运行的产物生成方式，明确已做/未做；不再全归“等 operator”。
仍不做 root/sudo、集群写/server dry-run、真实账号/库、旧realm、NFS/配额、镜像导入、
DNS/正式TLS/网关变更；当前4320和全部旧数据保持。完成后由用户通知统筹，不自动发消息。
