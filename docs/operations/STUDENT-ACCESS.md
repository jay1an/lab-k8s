# 校外访问方案讨论稿

2026-12-24。现有内网和 Tailscale 入口照常使用，本文没有改变任何人的访问权限。

**建议保留独立的运维 VPN。** 学生校内走内网，校外优先使用学校已有的统一接入服务，只放行学生需要的网站。若学校没有合适的接入服务，可用独立的学生网关做小范围测试。先确认学校能否转发长连接、保留原域名、限制大流量，再决定是否采购。

## 带宽要分开算

| 访问方式 | 哪些数据要出实验室 | 谁负责接入 |
| --- | --- | --- |
| 内网写代码、提交训练 | 本地内网访问，训练读取公共库也留在内网 | 实验室 |
| 从校外浏览器使用终端、编辑器和 Notebook | 按键、文件、图表、输出和预览都会占用校外链路 | 学校接入或学生网关 |
| 工作区内安装个人远程软件 | 仍占用实验室出口，还可能经第三方中继 | 每位学生需自行管理设备和账号，实验室仍需处理离组和网络权限 |

现有工作区以普通用户运行，外连有范围限制。让学生在里面安装个人 VPN 不能解决工作区关机后如何登录和启动的问题。本人下载、同步或开远程桌面仍会产生出口流量。大批量数据传输宜留在内网，学生网关可按账号设置并发和速率上限，运维通道分开计量。

Headscale 管理设备和路由。Tailscale 会优先尝试直连，连不上时才可能由 DERP 中继。不能用所有人的总传输量估算 VPS 带宽，也不能假设中继成本为零。是否值得保留现有中继，应结合实际中继流量和账单判断。参见 [Tailscale 传输路径](https://tailscale.com/docs/concepts/traffic-routing-through-tailscale)和 [Headscale 中继说明](https://headscale.net/development/ref/derp/)。

## 学生使用自己的 Tailscale 账号

如果目标是免去学生对实验室 VPS 和 Headscale 的依赖，可以把个人远程连接作为选项。学生的电脑和工作区加入同一个个人网络，使用 Tailscale 官方协调服务，优先直连，必要时通过官方 DERP 中继。前提是两端都没有另外借道实验室 VPN。此时实验室 VPS 无需转发这些连接，但学生在校外从工作区下载 10 GiB 内容，实验室仍要向外发送约 10 GiB 数据，另有协议开销。官方中继的吞吐和延迟也需要实测。见 [Tailscale 连接类型](https://tailscale.com/docs/reference/connection-types)。

12 月 24 日核对三个已开通包源的工作区网络范围，现有规则只允许指定内部目的地，尚未放行到官方协调服务及中继的直接连接。[用户态模式](https://tailscale.com/docs/concepts/userspace-networking)解决容器没有 TUN 设备的问题，仍需满足[外连要求](https://tailscale.com/docs/reference/faq/firewall-ports)。未改动现网规则，也未用学生账号测试。

若安排试点，应保留独立的工作区启停入口，限制个人连接只能访问本人的工作区服务，核对离组后的撤权和工作区重建后的行为。如果还要保护实验室出口，应在工作区出口做流量控制，仅限制门户带宽无法覆盖个人直连。网页终端、VS Code 和 Jupyter 仍需单独验证浏览器访问。

## 只映射门户有什么影响

门户和 Coder 共享 `coder.lab.apple1ab.site`，统一登录还会跳转到 `idp.lab.apple1ab.site`。网盘独立使用 `cloud.lab.apple1ab.site`。使用独立应用子域名时，还要让客户端能够解析并验证 `*.apps.lab.apple1ab.site`。只发布门户首页，不能完成整条登录和开发流程。参见 [Coder 网络要求](https://coder.com/docs/admin/networking)和[应用子域名](https://coder.com/docs/admin/networking/wildcard-access-url)。

[花生壳的说明](https://hsk.oray.com/news/59486.html)提到支持 WebSocket，HTTPS 映射使用 WSS。仍须核对具体套餐、域名、连接时长、并发和实际带宽。建议用独立入口限制可达范围，禁止直接转发整个内网网关。反向代理看到的来源可能只是内网代理的地址。保持 HTTPS、正确的原始域名与回调地址、可信转发头和统一认证，启用多因素认证。管理界面、集群接口和 NAS 只对运维开放。参见 [Keycloak 代理配置](https://www.keycloak.org/server/reverseproxy)和 [Coder 安全建议](https://coder.com/docs/admin/security/security-best-practices)。

## 校外试点的验收顺序

1. 使用未连接实验室 VPN 的校外设备与专用验收账号，完成门户登录、工作区启动、停止和再次进入。
2. 实测网页终端输入与重连、VS Code 打开和保存文件、Jupyter 执行单元格和内核重连。闲置一段时间后再次操作，确认长连接未被代理提前切断。
3. 若允许校外访问网盘，在验收目录上传、下载并比对文件。保持一条大文件传输，同时观察第二个账号的终端交互是否受影响。
4. 分开记录学生出口、映射服务和 VPS 的流量，确认停用试点账号后访问收回。校外方案通过前保留当前访问方式。
