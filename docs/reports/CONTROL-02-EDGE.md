# 02 正式 Web 网关与路由交接 · 2026-12-16 新加坡时间

## 已切换的流量

01 的 dnsmasq 已将 coder、idp、cloud、*.apps 四组 lab.apple1ab.site 名称指向 192.168.1.206。其余实验室域名和 DNS 服务留在 .205。02 的 lab-edge.service 监听 .206:443。01 的兼容入口继续服务固定 .205 的两个工作区和旧客户端，暂勿停用。未改 UI。

01 负责 ACME，lab-edge-send.timer 通过限源、限定命令的账号投递证书。02 的 lab-edge-rotate.timer 校验后切换证书并在变更时重启网关。实际投递、轮换任务和 HTTPS 验证成功，首次自然续期仍需观察。DNSPod 凭据留在 01。

02 上的 Coder 与 Nextcloud 出站策略允许 .206:443。Nextcloud 内部 IdP 映射已切到 .206。02 Pod 网段只新增限定的 OIDC 请求和 Coder /healthz 的 GET、HEAD。集群探针的发现请求与健康检查均为 200，普通 Pod 请求 /lab/ 仍为 403。

浏览器使用真实 DNS 以 r22b 从 Coder 单点登录 Nextcloud，定向 .206 的 DAV 临时文件写入、读取、摘要比对及删除通过。五身份资料库权限复测通过。cloud-0 四容器就绪。01 发布、归档监视和备份任务正常。

若仅需撤销四组 DNS 变更，在 01 的 development 目录执行以下命令。脚本检查原备份及配置漂移。此操作保留 02 的数据、内部 IdP 映射及网络策略。若 02 网关完全不可用，还需另行将 Nextcloud 的 IdP 映射改回 .205 并安排受控重启。禁止恢复旧数据库或重跑应用切换。

```bash
sudo /usr/bin/python3 -IB scripts/operations/control02/edge_switch.py --rollback
```

## 子网路由交接待办

01 仍为 192.168.1.0/24 主路由，100.64.0.1。02 tailscaled 已启用，转发已开，状态 NeedsLogin。保留独立节点身份。VPS 管理员执行以下命令，密钥只在 02 交互提示中输入。

```bash
sudo headscale preauthkeys create --tags tag:lab-router
```

在 01 执行注册。

```bash
ssh -t lab-control-02 'sudo /usr/local/sbin/lab-edge-enroll'
```

在 VPS 执行 `sudo headscale nodes list-routes`，确认 02 的节点 ID、标签及路由。如未自动批准，使用 `sudo headscale nodes approve-routes --identifier <02数字ID> --routes 192.168.1.0/24`。如版本不支持该命令，先核对 headscale version 和对应帮助。

确认 02 在线、路由已批准且独立客户端能访问 02 后，在保有内网管理通道的前提下于 01 执行 `sudo tailscale set --advertise-routes=`。核验 02 成为主路由，从异地客户端检查 DNS、门户、登录和网盘。如失败，立即在 01 恢复 `sudo tailscale set --advertise-routes=192.168.1.0/24`，复核批准状态。保留 01 客户端及 DNS 服务，检查远端 DNS 依赖。

## 论文归档已预部署，待路由交接后开放

学生仅查看本人提交，教师和具教师组权限的管理员确认。按发表年份归档，不分期刊和会议，不处理毕业论文。私有接收位置为 NAS research-archive/manifests/lab-papers-v1，按 by-year/YYYY 分目录。原始提交位于 nextcloud-data/lab_papers，两处纳入现有备份范围。与旧共享归档分开。02 只读挂载 /paper-receipts。应用当前禁用，四身份均返回 404。01 两个服务已用 UID 99 空队列运行成功，定时器未启用。隔离环境已验证跨年、重复处理、隐私及回执恢复，生产未提交测试论文。

路由验收完成后在 01 的 development 目录执行以下命令，再核验定时器、接收日志及后续备份。

```bash
sudo /usr/bin/python3 -IB scripts/operations/control02/paper_jobs.py --enable &&
/usr/bin/python3 -IB scripts/operations/control02/paper_release.py --enable &&
/usr/bin/python3 -IB scripts/operations/control02/paper_verify.py --live
```

若权限验收失败，执行 `kubectl -n lab-cloud exec cloud-0 -c app -- php occ app:disable lab_papers` 关闭入口，保留提交、事件和回执。不得将私有论文复制到公共资料库。
