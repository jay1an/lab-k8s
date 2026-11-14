# W2 五字符密码评估（R6J 修订）

固定官方 v2.38.7（SHA-256 `5f21f1f1…891859`）的建号/重置校验拒绝 5 位与低熵密码；
登录只验证 PBKDF2 哈希。用户要求新设/重置继续支持 5 位。

## 方案取舍

- **直接写 Coder 密码表：明确排除**，不作为运营方案；仅用于旧密码兼容测试。
- **独立 IdP + 官方 OIDC：唯一推荐方向**。官方二进制 `coder server --help` 提供完整
  OIDC 选项（issuer/client/scopes/groups/allow-signups/email-domain），未观察到许可门；
  `help` 存在不等于可用，仍需真实 IdP 验证。
- **上游补丁：仅成本对照，不实施。**

## R6J 实际进展与本机阻塞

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
