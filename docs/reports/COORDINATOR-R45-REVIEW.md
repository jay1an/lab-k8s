# R45 入口与角色复审

2026-12-12。核对 W1 `38797ad`、W2 `44176ee` 的提交和报告。两份候选可继续准备，当前暂缓 W4 正式接线和 W5 验收。

| 核验项 | 结果 |
| --- | --- |
| Nextcloud 后端 | `192.168.1.205:8080/status.php` 返回 200，版本 34.0.6，维护关闭 |
| DNS | 向 `.205` 查询 `cloud.lab.apple1ab.site` 返回 `.205` |
| HTTPS | 直连 `.205` 并指定 cloud SNI，TLS 握手报 alert 80，请求没有进入 HTTP。Coder 门户和现有 IdP discovery 仍返回 200 |
| W1 测试 | 3 项通过，覆盖合成网关的新增路由、拒绝错误证书输入、保留已有 Host |
| W2 测试 | 4 份配置 JSON 解析通过，Nextcloud 侧 provider、群组同步、角色映射、撤权和账号关联尚无实际证据 |

## 请转发给 W1

从 `38797ad` 续做。现场 DNS 已能解析，HTTP 后端健康，cloud 域名 TLS 握手仍失败。准备增量 Caddy 候选和可回退操作单，优先增加仅覆盖 cloud 的独立公信证书。用真实公开证书 SAN 和实际网关布局做验证。查清 Nextcloud 看到的代理源地址，验证直连 HTTP 和经代理 HTTPS 的兼容性。全局 URL 覆盖需限定为代理来源，或由实测反向代理识别替代。不要建议把私网地址写入公共权威 DNS，以现有校内 DNS 和 VPN split DNS 为范围。交精确 HTTPS 入口及页面/WebDAV 路径，记录旧入口与 Coder、IdP、应用通配域的对照结果。需 root 或改动现网的步骤交统筹。更新 `docs/reports/W1-R45.md`。

## 请转发给 W2

从 `44176ee` 续做。交付 Nextcloud 34.0.6 兼容的 `user_oidc` 具体版本、provider 和登录门控配置，并在隔离实例跑登录、群组和权限的正反例。使用不可变 issuer/subject 关联账号，既有账号按明确规则核对后再绑定。角色按完整群组路径或不可变 ID 做精确匹配。把普通访问资格与资料管理员、Nextcloud 站点管理员、Lab Policy 管理员委派拆开，验证仅有委派组而无师生资格时的行为。明确 `lab-users` 的生成或真实可用组名、站点管理员如何得到实际 Nextcloud 权限、撤权对浏览器和 WebDAV 的生效边界。向 W4 交门户可读取的受信字段及脱敏响应；若暂无门户角色投影，明确由 Nextcloud 显示资料角色。维持本地应急 `admin` 入口。更新 `docs/reports/W2-R45.md`。

W1 与 W2 可并行。W2 的本地隔离验证无需等现场 HTTPS，W2 的现场验证依赖 W1 入口。正式接线和 W5 固定版均待复核。

## 第二次复审（2026-12-12）

| 交付 | 独立复测 | 判定 |
| --- | --- | --- |
| W1 `03f7d93` | 4 项单测通过。独立命令探针以普通文本作为证书和私钥并手填 SAN，退出 0、报告 `certificate_added: true`，但 `--output` 仅包含摘要，不能作为 Caddy 候选配置。现场 DNS `.205`、Nextcloud HTTP 200，指定 cloud SNI 的 HTTPS 仍为 TLS alert 80。Coder、IdP、应用通配域为 200/200/400，证书验证通过。 | 渲染、实际证书和现场代理转发待验。 |
| W2 `db1e955` | 5 份 JSON 均可解析。上游 8.13.0 声明兼容 Nextcloud 29–36、PHP ≥8.2，示例中主要 OCC 参数存在。实际 mapper 仍为 `full.path=false`；白名单允许只有委派组的账号登录。上游登录路由用数字 provider ID，`/login/nextcloud` 不能作已验证入口。无安装、真实登录、WebDAV 或撤权矩阵。 | 角色字段和入口待修，站点管理员实际授权仍需联验。 |
| W4 `1fec303`（报告 `30dd72a`） | 独立复跑 3 项 R45 用例及 TypeScript 检查通过。默认关闭，普通成员与 Coder 入口正常，未推断资料管理员；无实际 Nextcloud 登录或目录证据。 | 前端底稿可保留，正式入口继续关闭。 |

不设置 R45 固定验收版，不发 W5。转发下面两个补项，W1/W2 可以并行；W4 暂不用再派。

### 转发 W1 · 可实际安装与验证的 HTTPS 候选

沿用 `w1-platform-storage`，从 `03f7d93` 继续。请把 `cloud-gateway-plan.py` 的输出拆为可供 `caddy validate` 使用的完整候选与脱敏摘要；输入已有网关配置时只加入 cloud 路由和独立证书。含不存在、非 PEM、SAN 不含 cloud、过期、证书私钥不匹配的负例；不要把手填 SAN 当作证书证据。更新 README，统一使用仅覆盖 cloud 的公信证书及校内/VPN split DNS，保留 coder、IdP、apps 现有证书、入口和路由。给出一个可以执行的现场步骤，明确 DNS-01、续期、准确代理来源、保留直连 HTTP、`caddy validate` 和回退。用隔离目录说明外部存储如何对同一 NAS `datasets/models` 提供师生只读、资料管理员可写，备份/归档/个人盘不挂载。实际证书签发、root 读写和网关切换交统筹，不读取或提交私钥。交提交号、复现命令、隔离证据和仍须现场验证的项。

### 转发 W2 · 固定角色门控并跑实际登录矩阵

沿用 `w2-round6-auth-evidence`，从 `db1e955` 继续。统一配置和报告，使用完整 Keycloak 群组路径或稳定 ID 做精确授权，去掉仅依赖末级组名的判断。学生/教师是登录资格；资料维护、Nextcloud 站点管理和 Lab Policy 管理分别加在原账号上。只有委派组但没有师生身份时应拒绝普通 SSO，独立本地 `admin` 仅应急。按你固定的 Nextcloud/user_oidc 版本从实际生成链接取得数字 provider ID 和准确 callback，不用 `/login/nextcloud` 占位。隔离实例测学生/教师只读、本人账号加资料委派可写、平台管理员无 Nextcloud 管理权、站点管理员的独立授予与撤销、同名本地账号不静默合并、委派组同名异路径不匹配，以及浏览器/WebDAV 的撤权行为。交角色契约、脱敏证据、命令和提交号；若无安全的门户角色投影，明确不显示资料管理员标记。可以用隔离 HTTPS 先做，现网验证等 W1。

W1 公信 HTTPS 和 W2 角色矩阵齐备后，统筹用实测链接和角色契约核对 W4，不使用占位链接。合流并固定 ref 后再给 W5 做联验。
