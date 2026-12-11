# 发给 W1 · 旧地址、网关、DNS 和证书退役包

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage`，从中央 `/home/jay1an/coder/development` 的 `8e0c022` 取本轮基线。可与 W2、W3 同时盘点、准备和做隔离测试。现场变更由统筹执行，需 sudo 的宿主机命令由用户在终端执行。Worker 保持只读现场操作，避免输出凭据和私钥。清理范围是旧接入配置、旧证书和旧信任引用，用户数据及现行备份保留。

依据中央 `docs/reports/COORDINATOR-PUBLIC-DOMAIN.md`、`scripts/operations/lab-domain-stage2.py`、`deploy/platform/network-current.json` 及 `target/prepare-policy-r41r-1d854ca.dvGuoUVX/checks/legacy-readonly.json`。控制节点已无 `10.0.0.179`，现有 NFS PV 无旧地址；兼容 unit 已停用但文件仍在。Longhorn 两个备份目标都在 NAS `192.168.1.201`，含旧控制盘备份的已迁档案。新域名、公开证书和 LAN/VPN 两条访问路径必须保留。

1. 盘点三节点上的旧地址、路由、unit、fstab/exports、DNS/hosts 和旧存储消费者，并核对当前 NFS/PV、NAS 备份目标。指出仍会生成旧地址的现行部署输入，历史报告和测试 fixture 保留为历史记录。涉及 root 才能观察的项交一条只读命令或探针，附需在哪台节点运行以及预期输出。
2. 从当前生效 Caddy 配置和 DNS 来源生成差异包。逐个识别旧 Coder、旧 IdP、旧应用通配符及相关规则，用精确主机名生成最小撤除计划。区分候选旧域、其他还在用的站点和已停用历史配置。核查 LAN DNS、集群 CoreDNS、Headscale split DNS 各自职责。现有公开证书、私钥和续期路径保留，报告实际续期状态。VPS、Headscale 控制面地址和新域 DNS 路由维持现场配置。
3. 生成默认只读的变更预检、可回退的网关/DNS切换和明确白名单。先使旧入口停止被服务，再核对旧证书已无 Caddy、Pod、启动脚本或其他信任消费者。旧证书和旧私钥按专属路径处理，回退窗口内在本机受限目录留存，窗口结束后按批准清单清理。保护现网 NAS、Longhorn、home PVC、数据库及整个 `/data`。验证错误主机、仍有依赖、其他站点同证书或输入不全时拒绝执行相应退役步骤。

交 `docs/reports/W1-R42.md`、本地提交和准备包，列出每个 hostname、unit、证书归属及回退操作。最终执行依赖 W2 的 CA/回调清单、W3 的新模板与工作区验收、W5 联验通过。把需要用户 sudo 的命令汇总给统筹。
