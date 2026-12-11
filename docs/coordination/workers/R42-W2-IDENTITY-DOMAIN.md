# 发给 W2 · Coder 与 Keycloak 旧域名回调及 CA 收口

沿用 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`，从中央 `/home/jay1an/coder/development` 的 `8e0c022` 获取本轮基线。可和 W1、W3 同时开始。现网 Policy 已发布 `1d854ca`。现网公开 Coder、IdP 和应用域为 `coder.lab.apple1ab.site`、`idp.lab.apple1ab.site`、`*.apps.lab.apple1ab.site`。准备和测试在本地或隔离环境进行，真实集群、数据库、账号和 Secret 只由统筹操作。日志只列必要的公开主机、对象和核验结果。

依据中央 `docs/reports/COORDINATOR-PUBLIC-DOMAIN.md`、`target/prepare-lab-public-domain/stage3.py` 及最新 `target/prepare-policy-r41r-1d854ca.dvGuoUVX/checks/legacy-readonly.json`。现网 Coder Pod 仍有指向旧 Coder/IdP 的 hosts 别名和 `candidate-ca` 挂载，Keycloak 还保留旧登录/退出回调。先以只读方式核对部署启动参数、ConfigMap、Keycloak realm/client 和门户身份配置。确认实际生效来源，查明 Coder OIDC 发现、换码和注销在容器内是否能用系统 CA 验证公开入口。

1. 准备 Coder 服务端和身份侧最小改动，分清哪些旧 hosts/CA 引用可在兼容阶段去掉、哪些必须等工作区迁移完成。所有前台回调、退出回跳和应用通配符按线上新域精确核验。列出旧回调、旧退出 URI、旧 origin 及旧信任挂载的删除补丁，限定本实验室现有 realm/client。保留账号、角色、会话策略、密钥、租额、存储绑定及现行测试自动停止范围。
2. 为公开域 OIDC 登录、登出、重新登录及 `/users/me` 与 Lab `/me` 同身份做正例。准备关闭旧入口前后的对照。覆盖旧回调被拒绝、新回调仍成功、后端 TLS 验证开启。若当前 Portal 身份 JSON、内部发现或证书链仍有旧值，单列证据与最小修订。若必须滚动 Coder 或 Keycloak，给出影响面、步骤、健康检查与回退命令。证书校验严禁降级。
3. 和 W3 对齐哪些 Pod 或模板版本仍可能使用 `candidate-ca`、`lab-coder-ca`。列出清理后还可能重建旧 ConfigMap 的维护工具。证书文件由 W1 负责，交 W1 一份对象和依赖清单。等统筹确认两套模板及 `blush-mollusk-13` 验收通过后，才执行旧回调与信任项清理。

交 `docs/reports/W2-R42.md`、产品提交、分阶段补丁／回退路径，注明本机、隔离与只读现场证据。保留 Policy `r22b` 的「已释放」和真实登录作为回归检查。
