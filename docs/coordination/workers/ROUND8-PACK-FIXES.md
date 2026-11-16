# R8 实际部署产物修订：先 W1/W2，再 W3；W4 已通过

中央产品点 `c4ae6f5`；共同定位 `coordination-round8-pack-review-v1`。先阅读中央
`/home/jay1an/coder/development/docs/reports/COORDINATOR-R8J.md`。
本轮不是重做身份、退出或既有准入规则：旧 21/11/5 项、退出组件 6 项和真实浏览器
12 项通过，W4 收尾。只有实际跨组件部署包仍失败。

沿用原工作树/分支，不开新 worker/分支、不自动发送其他会话消息。统筹只指导/合并/独立
验收。W1/W2 可以同时工作；W3 可先修自己的校验/路由，但最终集成必须在 W1/W2 本次
产物提交之后。用中央共享目录读取其报告/commit，再明确 cherry-pick 哪些提交；保留
自己工作，不整树覆盖其他人的目录。最终报告不允许用旧 R8 producer ref 代替本轮合流。

## 冻结的消费关系

- PG Namespace `lab-candidate-r8`，**Service `postgres:5432`**，实际选择器须相符。三库
  coder_candidate_r8 / policy_candidate_r8 / keycloak_candidate_r8，独立 *_role，PV/PVC
  candidate-pg-data / candidate-pg-backups，Retain；主机新目录统一
  `/data/lab-candidate-r8/{postgres,postgres-backups}`，现场先查归属和冲突。
- IdP `lab-idp-candidate/keycloak`，公开 issuer
  `https://idp-candidate.lab.internal/realms/lab-candidate`，独立 PG、生产 start。
  候选客户端 coder、五位含纯数字密码、zh-CN；不接旧 realm/库。
- **门户唯一公开 origin 为 `https://coder-candidate.lab.internal`**：/lab/、深链接及
  /lab/signed-out → Portal；精确 Lab API 前缀 → Policy；其余官方路径 → Coder。
  app wildcard 沿用 *.apps.coder-candidate.lab.internal。不要新增 lab-candidate 域名。
- W1 原始 PG 文件为 `deploy/platform/new-pilot/postgres-candidate.yaml`，其实际输出
  postgres.yaml/plan.json/volumes.json 等由输出根传给 W3；不要猜 candidate-pg.yaml。
- W2 原始身份文件在 `deploy/candidate-config/identity/`，Policy 源在
  `services/lab-policy/deploy/lab-policy.yaml`。W2 提供显式输出命令与清单映射，包含
  policy.yaml、idp.yaml（含初始化资源）、coder-oidc-only.patch.yaml、阶段/公开身份配置。
  不提交私有生成文件；W3 支持指定真实输出目录并核对来源/hash，不假设目录已经存在。
- W4 产品已通过，发布源 `deploy/lab-portal-candidate/` 与 web/lab-portal；W3 负责最终
  网关/NodePort/网络覆盖，可在自己平台目录对 Portal 做覆盖，不修改 W4 页面。
  W1 等共同最终 ref 后复用/打包，不能为去掉 blocker 编造镜像 digest。
- Policy public 8099/internal 8100 契约、两个真实 Coder UUID 范围、aggregate ledger/helper/准入保持。
  初始零额度；Home/Namespace/准入与实际模板发布均核验后单独激活；降级不能留下旧激活文件。

## 验收程序与界限

独立反例在 `scripts/review/r8j-platform-probes.py`，原检查在 r8f-readiness-probes.py 和
r8-pilot-input-probes.py。只跑自己相关正反例及真正共用产物合流，不反复跑 R6/R7 全套。
新增脚本的旧调用若因新明确参数而变化，交接口和真实输出供统筹适配；不能把拒绝判据改弱。
TLS/镜像/密钥缺失时可输出清晰 blocked 计划；真正执行包不能混用示例 UUID/假摘要/空 CA。
全 stub 只验证协议，不作为“共同部署包准备完成”的证据。

仍无 root、sudo、任何集群写/server dry-run、真实账号/库、NFS/配额/mount/chown、镜像导入、
DNS/正式证书/网关切流授权。只做本机合成/离线生成与非特权只读。旧平台/4190继续退役并
保留数据；当前 cand-d0a92463f0/4320 与原 TTL 不改、不重启、不覆盖。
