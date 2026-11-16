# R8 执行路径定点收尾：仅原 W2、W3

中央产品合成点 `4364af1`，定位 `coordination-round8-execution-review-v1`，含 W1/W2/W3
本轮全部提交。先读 `/home/jay1an/coder/development/docs/reports/COORDINATOR-R8P.md`。
W1 本轮四项修复已通过，W4 已过，不给两者重派；不新增 worker/分支/会话或自动消息。
统筹只合流/指导/独立验收，不代修产品。

W2 负责真实脚本执行、来源根和管理 HTTP 边界；W3 负责最终 OIDC 配置/TLS/全平台引用与
实际 producer 消费。按对应 R8X 提示词做。W3 可先修自己代码，但最终合流报告必须记录
本次 W2 commit 与同 checkout 的产物 hash，不再把“等 W1/W2”写成已完成交付。

共同约定不变：新 PG `lab-candidate-r8/postgres`，三独立 *_candidate_r8 库/角色，Retain；
唯一门户 origin https://coder-candidate.lab.internal，apps wildcard、独立 IdP 候选 realm；
单一 OIDC、禁止 signup，五位密码；初始零额度、真实 Home/准入/模板发布后单独激活。
精确 RO scopes、管理与成员角色分离、helper/ledger/两个真实 UUID 范围保持。

验收入口：scripts/review/r8j-platform-probes.py（当前18项16过2失败）、
scripts/review/r8p-execution-probes.py（当前11项2过9失败）、旧 r8f-readiness-probes.py 与
r8-pilot-input-probes.py（11/21全过）。只跑受影响项，不能削弱判据；不要再跑旧身份49/32
矩阵或启动新的浏览器候选。finite 合成 HTTP 正反例与真正 --apply 路径可本机完成，不需要
真实集群权限。官方 Coder --write-config 可验证配置而不启动服务。

尚无 root/sudo、集群写/server-dry-run、真实账号/库、NFS/硬配额、镜像导入、DNS/正式证书/
网关变更授权。真实输入缺失应生成准确 blocked 文件，不能用假摘要/空引用变绿。旧平台/4190
不复活，数据/卷/备份保留；当前 cand-d0a92463f0/4320 与原TTL（21:26:39 SGT）不变。
