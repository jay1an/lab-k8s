# W2 五字符密码评估

## 当前结论（R6E-A）

五字符密码不采用写 Coder 密码表的运营方案；独立 IdP + 官方 OIDC 已在回环实测：
5 位新建/登录、管理员重置、4 位拒绝、旧密码失效、转换后 UUID 不变、Home 保持。
IdP 停用/密码重置/注销不会自动撤销已有 Coder 会话；需显式 logout/suspend/删除 key。
R6E-A 已修正 IdP logout 为 `POST .../logout`（204）并完成四凭据矩阵与清理测试；
R6E-C2 已用同一 owner 的 RO/ALL token 在相同有效请求上验证：只读 token 拒绝
创建/启动/停止/改参/删除/改名/改资料/建模板/建用户，ALL 同 body 成功；三处官方 500+rbac
单独归类。R6E-C1 已在有真实 workspace/build/参数与 Policy binding 的随机库中完成空 email → 保留域
映射 → 官方 `oidc_merge_state` 转换，UUID/workspace owner/template/参数/Home/binding 保持，
对照账号 B 与冲突回滚均通过。R6E-B 已把实验客户端收紧为登记 origin、逐跳 redirect 检查与标准 CookieJar（restart cookie
仅限已登记 HTTP 来源的窄适配），11 项负例证明拒绝发生在请求前。
以下旧章节保留为历史；未执行真实浏览器/TLS/生产部署。
（R6D 实测闭环）

固定官方 v2.38.7（SHA-256 `5f21f1f1…891859`）的建号/重置校验拒绝 5 位与低熵密码；
登录只验证 PBKDF2 哈希。用户要求新设/重置继续支持 5 位。

## 方案取舍

- **直接写 Coder 密码表：明确排除**，不作为运营方案；仅用于旧密码兼容测试。
- **独立 IdP + 官方 OIDC：唯一推荐方向**。官方二进制 `coder server --help` 提供完整
  OIDC 选项（issuer/client/scopes/groups/allow-signups/email-domain），未观察到许可门；
  `help` 存在不等于可用，仍需真实 IdP 验证。
- **上游补丁：仅成本对照，不实施。**

## R6D 最终实测

- Keycloak 26.8.2 + JDK 25 + 官方 Coder 2.38.7：5 位新建/登录、管理员重置 5 位、
  4 位拒绝、旧密码失效全部通过。
- OIDC 浏览器协议流程（回环）：Cookie/CSRF 通过。
- 旧 5 位账号 `convert-login` 使用 **`oidc_merge_state`**；数据库 `login_type=oidc`，
  全新 IdP 会话 UUID 不变，Policy Home 身份不变。
- 官方 schema 有 `users_email_not_empty`：空邮箱旧账号必须先映射到内部保留域，
  再 convert；改名不影响 UUID/Home，旧 5 位密码在迁移前仍可登录。
- IdP 停用/密码重置不会撤销已有 Coder 会话；`/users/logout` 会。
- 未知域账号 403，外部 redirect 不跳转。

未完成：非空 workspace scoped token（缺合成模板/provisioner）、真实浏览器/TLS。

## R6C 实测结果（Keycloak 26.8.2 + JDK 25 + 官方 Coder 2.38.7）

- 真实 Keycloak，最短 5 位：`12345` 可新建/登录；4 位被拒；管理员重置 5 位混合字符成功，
  旧密码立即失效。
- 官方 Coder OIDC 浏览器流程走通：Keycloak 登录页 → coderd 回调 → `coder_session_token`；
  `/users/me` 为保留域邮箱账号；Cookie 写操作需 `X-CSRF-TOKEN`。
- IdP 停用后既有 Coder 会话仍有效（200），证明不会自动全局撤销，需要显式会话/ token 处置。
- 旧 5 位密码账号可先官方密码登录，再走 `convert-login` 得到 state；绕过 IdP 后
  **Coder UUID 与 Policy Home 的 UID/GID/project/volume 保持不变**；但本次回调后
  `login_type` 仍为 password，**未完成到 OIDC 的切换**，不声称通过。
- 不再采用“直接写 Coder 密码表”的运营方案；本次写合成哈希仅为旧密码兼容测试。

## 仍待完成

- convert-login 完成回调后的 login_type 切换（当前失败）。
- 旧空邮箱账号的迁移设计/测试；本机只测了合成保留域邮箱。
- 非空 workspace/build/parameters 的 scoped token 正负例（需合成模板/provisioner）。
- IdP 密码重置/注销对既有 Coder API token 的完整矩阵。

## R6J 实际进展与本机阻塞（历史）

- 目标是 Keycloak **26.8.2** + OpenJDK **25** 用户目录解压运行（`start-dev` 绑定 127.0.0.1）。
- 本机 `java` 不存在，`/home/jay1an/coder/tools` 只有 go/node。
- 已尝试下载官方成品到忽略目录 `target/auth5/`：
  - `https://github.com/keycloak/keycloak/releases/download/26.8.2/keycloak-26.8.2.zip`
  - Adoptium JDK25 API
  - 命令 `curl -fsSL --max-time 600`；截至提交下载未产生文件，`download.log` 为空
    （网络受限/代理）。这是当前精确阻塞：**无 JDK/Keycloak 成品，未启动 IdP**。
- 因此以下最低交付仍**未完成**，不能声称 OIDC 可用：
  5 位新建/管理员重置、4 位拒绝、旧密码失效、OIDC 回调/Cookie、旧账号 convert-login
  前后 UUID/workspace owner/Home 不变、IdP 禁用/撤销对 Coder token 的影响。
- 受限 scoped token：统筹已实测 `workspace:read,template:read,user:read` 可 mint/读取，
  但“非空 workspace/build/parameters”正例需可用模板/provisioner；本环境无模板，未执行。
  写入/启动/删除/改模板负例同样待有数据后验证。

## 下一步（需环境/输入）

1. 允许外网下载或提供已核验的 Keycloak+JDK 包路径（版本/SHA 固定）。
2. 提供候选模板（或允许合成模板版本）以创建非空 workspace/build，用于 scoped token 正负例。
3. 拿到后按原任务跑 5 位新建/重置、4 位拒绝、convert-login 同 UUID/Home，再更新本报告。

## 结论

不采用写密码表方案；OIDC 是正确方向但尚未在本机证明，保持未通过；不修改上游、
不接现有 Keycloak、不改密码制度。
