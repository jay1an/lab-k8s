# 发给 W1 · 校外入口与证书续期验收准备

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage`。以中央 `67e162af2687e6d4b1942ceab8c7ce1309273746` 为对照，先读 `AGENTS.md`、`docs/STATUS.md`、`docs/reports/COORDINATOR-R42-LIVE.md`、`docs/reports/COORDINATOR-PUBLIC-DOMAIN.md` 及 `docs/requirements/workspace-connectivity.md`。本任务与 W3 并行。交付范围为本地验收脚本、只读证据和操作单。宿主机 sudo、配置变更和校外设备操作由统筹与用户执行。

1. 为 `win-test` 准备一份可直接粘贴的校外自测操作单。用手机热点等非实验室网络，对照未接 VPN 和接入既有 VPN 两种状态，记录实际 DNS 服务器、三个新域解析、系统信任下的 HTTPS，以及浏览器登录、退出、网页终端执行与一个实际工作区应用。主站为 `coder.lab.apple1ab.site`，IdP 为 `idp.lab.apple1ab.site`，应用为 `*.apps.lab.apple1ab.site`，当前内网目标 `.205`。用普通学生权限从已批准的测试端点验证预期可达范围和管理、NAS、他人工作区的隔离。用 `100.64.0.1` 的连通性结果单独记录 VPN 路径，应用访问以实际 HTTPS 和认证结果为准。
2. 利用已有证据和只读观测梳理 split DNS、子网路由和 ACL 的实际边界。给出当前 VPN 校外应用链路是否具备验收条件。VPS `8443` 仅在证据表明它阻塞校外连接时补一组正常客户端与 VPS 本机对照，并记录故障发生在 DNS、TCP、TLS 或应用哪一层。操作单限已授权主机和服务端口。
3. 核实 Let’s Encrypt 现行证书到期日和实际续期来源，当前到期时间为 2027-03-09 15:06 SGT。整理自动续期的验收步骤，覆盖续期任务、域名验证、证书链与通配域、网关验证及重载、失败告警、上张证书回退。若确认已有续期配置，优先复用已有机制。缺权限或缺环境时给出统筹需要执行的精确只读命令。生产证书签发、DNS 变更、网关重载和密钥保管均留给统筹与用户的正式窗口。

交付 `docs/reports/W1-R43.md`、校外操作单和必要的本地测试。每项写明命令、网络位置、预期、实测或待现场、证据路径。注明基线与实际提交，证据只记录脱敏结果。
