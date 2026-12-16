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

## 子网路由已交接

Headscale 已批准节点 7。02（100.64.0.3）持有 192.168.1.0/24 主路由，转发已开。01（100.64.0.1）已撤销路由发布，保留客户端和 DNS。两台节点均在线且具有 lab-router 标签。01 默认不接收对端子网路由，避免覆盖本地 LAN。验收时临时仅让绑定 tailscale0 的请求走表 52，确认源地址 100.64.0.1，目标 .206，网盘状态、IdP 发现和 Coder 健康检查均为 HTTPS 200。临时规则已撤销。未从异地终端验证分流 DNS 或其他 LAN 目标。

若需回退，在 01 执行 `sudo tailscale set --advertise-routes=192.168.1.0/24`，通过 VPS 的 `sudo headscale nodes list-routes` 确认 01 已获批准并发布，再视需要撤销 02 发布，并确认 01 成为主路由。

## 论文归档已上线

学生仅查看本人提交，教师和具教师组权限的管理员确认。按发表年份归档，不分期刊和会议，不处理毕业论文。私有接收位置为 NAS research-archive/manifests/lab-papers-v1，按 by-year/YYYY 分目录。原始提交位于 nextcloud-data/lab_papers，两处纳入现有备份范围。与旧共享归档分开。02 只读挂载 /paper-receipts。[论文归档入口](https://cloud.lab.apple1ab.site/apps/lab_papers/) 已开放。01 的接收服务每轮结束 45 秒后再次运行，审计每天 05:45 UTC 运行。两项服务已执行成功，两个定时器均已启用。隔离环境已验证跨年、重复处理、隐私及回执恢复。生产环境 r22a、r22b、r45-teacher、r8-admin 均经 OIDC 登录，页面返回 200，提交表单按学生组显示，匿名请求返回 401。生产未提交测试论文。

上线后手动运行日常备份成功，加密快照 `20261216T115823861563` 的数据库、应用和 NAS 文件通过校验。此快照尚未单独演练恢复。

复测命令为 `/usr/bin/python3 -IB scripts/operations/control02/paper_verify.py --live`。

若权限验收失败，执行 `kubectl -n lab-cloud exec cloud-0 -c app -- php occ app:disable lab_papers` 关闭入口，保留提交、事件和回执。不得将私有论文复制到公共资料库。
