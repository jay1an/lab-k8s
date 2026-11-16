# 原 W2：执行脚本必须真正跑通

沿用原 worktree `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 和现有分支，不新建。
先读中央 `/home/jay1an/coder/development/docs/reports/COORDINATOR-R8P.md` 与
`/home/jay1an/coder/development/docs/coordination/workers/ROUND8-EXECUTION-FIXES.md`。
共同定位 coordination-round8-execution-review-v1（产品4364af1）已含本轮三方提交。
只改 deploy/candidate-config/、必要 services/lab-policy/ 和 W2-R8X.md，不抢改W3/W4。

已通过：初始零预算/阶段降级清旧 SQL、真实 main.tf 打包、基本创建身份协议、旧身份/退出。
不重做它们，不重启当前4320；只补以下执行缺口：

1. 修 publish_template.py 全部 `tv[job][id]`/`tv[id]`/`template[id]` 取值。必须真正跑
   --apply 到 upload→version→poll succeeded→create→GET template/version→member PATCH拒绝→
   GET字段不变→结果文件，核对每步状态和 ID。当前中央有限合成 API 正例在 job 轮询前就
   TypeError，dry-run不能作为验收。不要删除真正 helper/gate/模板内容来使流程通过。
2. publisher/exporter 的 ROOT 从当前脚本 checkout 派生，或显式且可核验的来源根；不能
   硬编码 worker 绝对路径。统一配置经现有 validator 校验；导出记录当前实际 commit/
   dirty/hash/输入输出映射，W3能直接消费。输出来自别的工作树要拒绝或明确显式来源证据。
3. 两个管理 HTTP helper 必须检查初始精确 origin、每次 redirect 的目标后才发请求，不
   带 owner/Admin token 跟随跨 origin。当前两个回环端口的负例都收到了合成 token。
   可以默认拒绝 API redirect，也可只允许已登记的同源；保留正常同源请求。不能通过
   全局禁止测试请求/取消鉴权来“通过”；错误输出脱敏，不打印 token/password/code。
4. realm/client/user 409 不再无条件成功。新建之外，只有受控回读证明确实是本次新候选且
   secret/redirect/verified identity 等完全匹配才能复用，否则失败关闭、停止建 Coder 行。
   secret-out 使用本次私有目录，拒绝静默覆盖旧可用文件；失败不能先改坏既有 client secret。
   现有 positive fresh协议仍必须通过；补不同client配置409的拒绝和重复运行对照。
5. 给出从零管理/RO token 的实际初始化顺序/命令与私有文件映射：哪些是新PG/IdP先启动，
   怎样在不公开密码管理入口的情况下初始化官方Coder管理身份、签RO token，再切OIDC-only。
   不是仅列“先提供IDP_ADMIN_TOKEN/CODER_ADMIN_TOKEN”。只生成联合步骤，不操作真实集群。
   导出 policy/idp/OIDC patch/公开logout配置与required Secret namespace/name/key；W3最终
   需要消费同一份，接口不变时无需前端返工。

运行中央 scripts/review/r8p-execution-probes.py 的 W2 项及 r8j-platform-probes.py 的
publisher完整正例；协议已足以发现本轮错误，不需要等真实Kube才能做。补一项受控失败，
验证不会发布/输出错误的 ID；仅有 tar 或 dry-run不算完成。交 W2-R8X.md，逐项列真实
命令/退出码/已做与未做、实现commit/给W3的生成命令。完成后由用户通知统筹，不自动发消息。
无root/sudo、集群写/server dry-run、真实账号/库/旧realm、NFS/配额、镜像导入或网关变更；
数据/备份与当前4320及其TTL保持。
