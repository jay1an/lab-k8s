# 给W2的补充指令：保留5位密码，优先验证外部身份方案

该评估阶段已有关键实证；用户2026-11-16已选择独立身份服务+官方Coder OIDC，当前执行[R7](ROUND7-IDENTITY-CANDIDATE.md)，下文保留历史要求，不再作为“尚未选定路线”的当前限制。现场变更仍未授权。

用户已明确：**新设与管理员重置都必须继续支持5位密码，先评估其他方案**。
这不是批准改用官方强度规则，也不是授权改上游Coder或现有Keycloak。此指令补充R6F原任务，
无须重做其他worker的工作或切换干净分支。正在R6F开发时在自己的分支继续，并保全现有改动。

先从统筹目录直接读取（无需合并你的开发树）：

`/home/jay1an/coder/development/docs/coordination/AUTH-FIVE-CHAR-OPTIONS.md`

你继续负责配置/恢复/受限token等原修订；额外交一份有证据的方案评估，统筹不代写认证实现。
优先验证**成熟独立IdP（例如Keycloak）+官方Coder OIDC**，把“极小密码策略补丁”作为成本对照。
当前只评估及独立回环证明，不开始上游fork、不修改冻结API、不接现网身份。

最低交付：

1. 固定官方v2.38.7原始二进制确认OIDC在无Premium许可场景可用，列issuer/client/claims/
   callback/注册开关、账号login_type与密码入口实际语义。不能仅用最新文档或模拟协议宣称通过。
2. 独立用户态成熟IdP、随机合成库与账号，证明用户名+5字符新建、管理员重置为5字符、旧密码
   随重置失效、4字符拒绝，5位纯数字及混合字符均覆盖。可先用本地可信OIDC测试issuer验证
   Coder协议，但须明确模拟边界，成熟IdP密码策略未测就写未测；禁止借宿主socket/特权绕过。
3. 不要求真实邮箱：由管理员分配并锁定内部保留域email claim、可信email_verified、稳定sub，
   证明用户改显示名/username不会重新分配Coder UUID或认领别人账号；未知身份默认不得自动建号。
4. 合成旧5位密码账号先能官方登录，再通过受支持的convert-login流程绑定OIDC；前后比对Coder
   UUID、workspace owner、Lab subject/Home/UID/GID/binding。不要把新建同名账号当迁移。
   报告旧密码哈希是否能通过受支持方式迁移；不能则明确首次绑定/设置密码的实际用户操作。
5. 验证官方Cookie/CSRF、同源Portal与登录回跳；身份服务重置、禁用账号、撤销会话对既有Coder
   会话/API token的实际影响。不能假设IdP重置会自动注销所有Coder token，列出需显式处置之处。
6. 列出官方CLI网页登录/SSH/终端/IDE应用代理的认证接缝及需要W3/W4后续验收的项目。
   未运行真实workspace就不声称PTY/IDE/SSH通过；不改变lab-policy权限/配额/准入链。
7. 对照极小补丁需要改哪些上游位置（服务端/前端/重置/建号校验）、如何锁版本和追踪升级，
   不实施补丁。说明引入独立IdP与维护最小补丁各自运维/迁移成本，提出有证据的推荐。
8. 真实旧账号和Keycloak不读写，不取真实密码/hash/Secret。旧平台保留，现有realm/client不用。
   给准确未决项和回滚/恢复影响，禁止直接写Coder密码表作为日常建号/重置方案。

完成报告`docs/reports/W2-AUTH5-EVALUATION.md`，写精确版本、分支/commit、可重跑命令、实际断言、
模拟与真实边界、证据路径；产物/凭据不入Git。评估代码只放自己负责目录，其他owner需要的修改
先列输入和契约，不替他们改文件。root、集群写/server dry-run、真实库恢复/迁移、IdP现网配置、
DNS/TLS/网关仍留联合验收。无需新增worker。
