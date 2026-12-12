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
