# 给原W2：转换路线已定位，提交稳定完整的AUTH5证明

基线`coordination-round6-auth-review-v1`，先读ROUND6-AUTH-FINISH、COORDINATOR-R6C与
原`R6F-W2-five-character-auth-evaluation.md`。只需你继续，其他worker本轮已结束，不新增worker。
从干净基线建`worker/w2-round6-auth-finish`，不要整体cherry-pick含生成数据的109c866。
范围仍Policy（排除coderaccess）/candidate-config/独立auth实验与报告，不改上游或冻结契约。

## 先修已经明确的两处协议/测试问题

1. 构造转换起始URL时使用 **oidc_merge_state**，不是state。固定参考前端
   `site/src/pages/UserSettingsPage/SecurityPage/SingleSignOnSection.tsx`已经给出这一形式；
   原脚本?state=触发Incorrect login type，旧Cookie又让/users/me仍返回password，产生假象。
2. 正确转换可能使旧密码会话失效，不能立即用旧Cookie判定成功/失败。统筹独立诊断已经确认：
   改为标准参数后，真实users.login_type为oidc；全新CookieJar经过Keycloak重新登录返回200，
   UUID仍等于原bob_id。你需把这条真实流程写回实验，检查数据库+新会话+Home/owner/binding。
   不改断言为“旧cookie还能读就通过”，不伪造/users/me响应，不把统筹诊断冒充你的提交已通过。
   参考`scripts/review/r6c-auth-review.py --correct-conversion-parameter`的独立证据即可，不改它。

## 补完此前未执行的必测场景

3. 旧空email账号：用**随机合成库**模拟旧账号，测试内部保留域标识迁移/改名/大小写映射如何
   保持Coder UUID、旧密码兼容、workspace owner与Home绑定，不重建同名用户。真实数据不读写。
   若需一次性身份元数据迁移，明确步骤/回滚/所需权限；不得把直接改password表当日常密码方案。
4. 创建最小真实合成模板和非空workspace/build/parameters，不需要Kubernetes或GPU。允许自己
   loopback Coder+必要本机provisioner、terraform_data/coder元数据，不允许Kubernetes、hostPath、
   local-exec或真实计算资源。现有TF/mirror/helper输入仍可用。实际检查目标ID/参数，不用空列表
   200、自造HTTP响应或仅不存在UUID作正例。scoped token需正确header和请求字段/有效期单位，
   验证跨owner必要读取及创建/启动/删除/改用户模板等写被拒绝，all正对照实际可写。
5. 密码重置、IdP停用、IdP注销、Coder logout/suspend/撤销API key分别测已有Cookie/API token。
   已知IdP停用不立即注销Coder会话，不能当自动撤销。记录哪些需要显式官方API、何时确认完成、
   失败时如何报告。不要先实现现网账号同步器或签发全权限生产token，只做合成闭环与接线方案。
6. 正式候选未知身份不能默认自动建号。当前实验ALLOW_SIGNUPS=true仅证明新用户基础能力；
   补预建/绑定账号与拒绝未知subject用例，email claim固定可信、不可由用户随意更换认领他人。
   保持不自动将owner/IdP角色映射为Lab管理员。回跳检查包含受控/lab/路径，拒绝开放重定向。
7. HTTP客户端是协议模拟，不要称真实浏览器验收；手拼全部Cookie到表单action的做法不得直接
   进入产品。用标准CookieJar/明确目的地约束，若本机HTTP必须适配Cookie标志，写明原因/边界。
   不绕过state/nonce/issuer/email_verified，不把实验调试行为包装成生产安全证明。

## 实验自身必须收干净

8. ROOT目前是正确的，不必为旧services/target目录再次乱改。所有输出放真正被ignore的target。
   本次原提交跟踪了507个生成文件（约193MB），包含H2和日志；从新干净基线只提交源码/测试/
   报告，不提交JAR/DB/private key/运行日志/results原始环境。不要发布原109c866或覆盖旧取证分支。
9. 每次运行使用自己的唯一输出目录/realm/随机库，保护已有输出，不盲删kc目录；跟踪本次创建的
   Coder库、Policy库和所有启动进程，在成功、异常、启动超时、Ctrl-C时都清理自己的资源。
   你当前finally没有DROP policy_db；start_coderd在wait失败时也可能留进程。不要按prefix全局清库。
10. 日志权限0600并脱敏URL code/state/Cookie/token/私钥；报告只写判定和必要身份定位。
    给完整可重跑命令、精确版本/source_ref、实际通过/失败/未执行项，不能把Home静态行不变
    或旧会话残留当成有运行工作区的迁移证明。

工具路径沿R6C-W2：JDK/Keycloak已校验可执行，复制Keycloak到自己的独立目录，JDK只读复用。
提交小而可验的源码后再跑完整套件，报告`docs/reports/W2-R6D.md`并更新AUTH5-EVALUATION。
若真正阻塞，给具体可复现命令/错误并继续不依赖步骤，不重复“需要下一轮验证”。
本轮只完成独立证明与候选接线输入，不改现网、上游Coder、系统配置或密码制度，不执行root/
集群写/server dry-run/真实恢复/已有Keycloak/Caddy/DNS/TLS。4190保留。
