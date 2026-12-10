# 实验室门户 HTTPS 域名切换

2026-12-10 新加坡时间。范围限控制节点上的实验室候选服务。Headscale VPS 和计算节点配置保持原状。

## 已上线

- Let's Encrypt 证书安装在 `/etc/lab-portal/certs/`，2027-03-09 15:06 SGT 到期。Caddy 使用 `lab-public-domain-20261210`，加入新门户、身份和应用通配符三个匹配。自带系统信任和 Node 22 默认信任均通过 TLS 检查。保留旧候选匹配以兼容运行中工作区。
- CoreDNS 仅将 `lab.apple1ab.site` 转发到 `192.168.1.205`。运行中工作区实测主站、身份、应用域均解析到 .205。
- Keycloak 保留既有 realm/client。新旧精确回调和退出 URI 可并存，OIDC discovery 宣告新身份域。部署更新时临时用 Recreate 规避单副本滚动期间的缓存组网冲突，完成后恢复原策略。
- Coder ConfigMap 与 Deployment 启动参数同时更新。前次只改 ConfigMap 时，旧启动参数覆盖了新 issuer 并使 Coder 短暂不可用，恢复旧入口后用完整配置重试成功。Lab Policy 更新对外地址和应用域。
- 两个既有测试账号 OIDC 登录真实回调通过，Coder 与 Lab API 返回同一身份和预期角色。发现 Policy 的旧 Coder 读取 Token 返回 401，沿用现有轮换流程以原三项只读范围续发七天。工作区接口恢复 200。
- `r22a/blush-mollusk-13` 的 Pod UID 保持，启动次数为 0，Coder Agent 已连接。真实认证后访问新网址的网页终端、JupyterLab、浏览器 VS Code 入口均返回 HTTP 200。桌面 IDE 只覆盖了 Node 默认 TLS 信任校验。

## 门户与续期

R40 对应源码 `0645c9e` 与现网构建来源一致，使用已有基础镜像、Node 和构建依赖按新配置构建。生产契约、样例、类型和静态包检查通过。首个 OCI 保留了私有构建目录的权限，Nginx UID 101 无法读取页面，现场得到 HTTP 403，发布检查恢复了上一版镜像及身份配置。

修正版对公开目录使用 0755，文件使用 0644。实际以 UID 101 运行 Nginx，在私有回环上验证首页、退出页、元数据、JS 和 CSS 均可读取。修正版 OCI `198c9538…` 已导入并发布。实际门户首页、元数据、身份配置和退出页均返回 200。使用上线后的身份配置完成 Coder 注销和 Keycloak 确认，回跳新域名并核对 state，两个身份接口均返回 401，再次登录要求输入凭据。两个既有账号重新通过登录，原工作区保持在线，网页终端、JupyterLab 和浏览器 VS Code 入口复测均返回 200。证据与操作副本在 `target/prepare-lab-public-domain/`。

控制节点可见的服务和计划任务中尚未核实 acme.sh 或续期配置。自动续期待签发环境或独立 DNS-01 续期配置接入。

## 旧域名再核对

2026-12-10，新加坡时间。新门户、新 IdP 和新应用通配符均通过系统 TLS 验证。现网 Coder 的对外地址、应用域和 OIDC issuer，以及门户身份配置，均指向新域。

旧候选的 Coder、IdP 和应用通配符在 `.205` 仍可解析。逐个发送旧域名的 TLS SNI，均收到 Lab Candidate Root CA 签发的证书，证书到期为 2027-05-16 13:56 SGT。旧门户和旧 OIDC discovery 实测 HTTP 200。控制节点 hosts 和 Keycloak 登录、退出回调仍有旧值，Coder 的 `candidate-ca` 和工作区的 `lab-coder-ca` 均包含旧根 CA。

运行中的 `blush-mollusk-13` 还有旧主机别名和旧 CA 挂载。现行 CPU 模板 `lab-cpu-small` 和 GPU 模板 `lab-gpu-t4` 的活动版本均仍把 `coder_access_host` 设为旧候选域名，兼容层的退役需先处理模板和工作区。此次只核对服务器和集群；用户终端的本地信任库未纳入。
