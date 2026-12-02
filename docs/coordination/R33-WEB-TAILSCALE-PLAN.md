# Web 申请与工作区自动接入 Tailscale

2026-12-02。用户希望只公开 Web 入口，让同学申请/启动工作区后自动通过 Tailscale 远程连接。本文件为接入方案，未执行网络/公网/账号/Secret/镜像变更。当前监控 R32G 独立收尾，不为此重启用户实例。

## 用户最新确认：本地 Coder，校外补充 Tailscale

- **局域网内**继续使用 Coder 原生网页终端、编辑器、SSH/桌面 IDE 连接方式，不要求同学安装或使用 Tailscale。
- **校外**通过公开的 Web 入口申请/管理工作区；需要额外网络连接时使用 Tailscale。公网 Web 可达时，Coder 网页连接仍可使用，不强制所有远程操作经过 Tailscale。
- 只有开通了远程接入的工作区需要随启动自动运行 Tailscale；Tailscale 在线不代表本地连接也要切换，两个入口可以并存。不按访问者 IP 猜测是否在校外并自动修改路由。
- 未开通 Tailscale、同学电脑未装客户端或注册暂时失败，都不阻断正常 Coder 使用、资源申请或工作区启动。门户把可选远程连接状态与计算/Agent 状态区分开。
- 统一/各自 tailnet 的管理方式仍待用户选择；此选择不影响本地 Coder 和当前监控功能验收。本轮未据此增加任何网络服务依赖。

## 使用流程

1. 同学从外网 HTTPS 网页登录实验室账号，选择规格并通过现有权限/额度校验。
2. Coder 启动工作区；已开通远程接入时，受管启动流程自动运行 Tailscale，并用平台提供的短期注册凭据加入网络。本地只使用 Coder 的工作区不强制开启。
3. 门户分开显示计算/Agent 状态与 Tailscale 连接状态，提供本人工作区当前地址与经过验证的连接方法。
4. 同学电脑加入相应 Tailscale 网络后，使用 SSH/桌面 IDE 等入口；仅需浏览器的用户继续用 Coder 网页终端/编辑器，无需另装客户端。
5. 停止工作区时连接离线并释放计算额度；删除工作区时回收该工作区的网络注册记录，个人磁盘保留。

**待用户选择：** 实验室统一 tailnet（推荐）或各自 tailnet。统一网络需管理员维护 Coder UUID 与真实 Tailscale 用户身份的映射；各自网络需用户首次授权加入自己的网络，不能凭门户用户名自动登录第三方账号。没有答复前不实施依赖归属的注册/权限逻辑。

## 公网 Web 范围

- 初期只需要对外 HTTPS 443：门户/Coder 与身份服务登录、OIDC 协议接口都必须能由浏览器访问，可同网关多域名复用 443；身份服务管理界面仍按现有管理范围限制。
- 现在的 `.lab.internal` 是内网入口，外网方案还需实际可达的域名/入口、DNS 与可信 TLS，重新核对 Coder access URL、精确 OIDC callback、issuer、CSRF AllowedOrigins、应用地址。
- 网关保 WebSocket；Coder Agent 与客户端都要能访问控制服务。数据库、NAS、Kubernetes API、工作区 SSH 不因本方案直接映射公网端口。
- Tailscale 用出站连接，不需要逐 Pod 开公网端口；TCP 443 可承担控制/中继，直接连接还取决于 UDP、NAT 和实际网络策略，不能承诺全部 P2P。试点要显示直连/中继并分别验证，不因能连网页就宣布工作区 VPN 已通。

## 工作区内部实现边界

- 保非 root、只读根、drop ALL、不挂 TUN；先验证用户态 Tailscale 方案，受管进程在工作区自己的资源限制内运行。不直接套用宿主机的 systemctl/普通 VPN 安装流程。
- 注册用的长期管理凭据只留平台后端；镜像、Git、Terraform 状态、日志和普通 API 不包含它。工作区只拿自己的短期、受约束注册凭据，不能任意申请标签或注册成其他用户。
- 首版优先验证临时节点身份：每次运行的状态放本 Pod 私有可写目录；门户以不可变 workspace UUID 映射当前网络地址，明确重建后 IP 可能变化。停止/删除按已登记的 device ID 精确回收，异常退出依赖有界清理重试；不靠名字前缀扫删。若以后要求稳定网络身份，再设计每 workspace 独立的受保护持久状态，不把所有工作区的 state 指向一份共享 Home 文件。
- Tailscale 连接不自动等于 SSH 服务可用。须先证明当前非 root 镜像可提供本人身份的 SSH/服务入口，或采用明确的端口代理；不默认 `tailscale up --ssh` 在当前权限下可用。不改变用户 UID/GID、Home 所属或给用户 root。
- 用户态代理不等于普通 ping 和任意程序都自动走 VPN；若后续确实要求透明 IP/ICMP，另评估网络设计，不能静默加 NET_ADMIN 或放开宿主设备。
- 当前 Web/Coder 入口保留；Tailscale 注册故障应明确显示连接不可用，并可重试，不伪造成功，不改变计算配额与磁盘绑定。

## 隔离与生命周期

- 每人只允许访问本人已授权工作区；共享协作必须另行授权。门户账号名、节点名和用户填的 hostname 不能成为授权依据。
- 同一个公共 tag 加入 tailnet 不代表所有权隔离；尤其 tagged device 不能直接假定由 `autogroup:self` 自动覆盖。规则必须针对可信用户→本人目标/端口实际验证。
- 权限撤销/停用/到期也要撤网络入口，不能只在 Coder 网页隐藏按钮。Tailscale 的平台权限独立维护，不能假设 Keycloak/Coder 注销自动撤销网络身份。
- Tailscale 不宣告 Pod/Service/NAS/控制网络的子网路由，也不当 exit node。跨用户/基础设施的原网络限制继续保留。

## 验证与后续派工

在归属选择明确后，先让 worker 完成一个隔离的非 root 自动启动/服务连接可行性样例，再实现注册与权限接线；不先大规模装到所有工作区。

原 W1 可负责缓存资产/最小镜像与用户态进程、SSH 入口可行性；原 W2 负责身份映射/受约束注册/回收契约；两者可独立研究。原 W3 在它们交付最小接口和可运行成品后接可信模板/生命周期/网络规则；原 W4 在服务端 DTO 后展示本人状态与连接方法。原 W5 最后验 A/B 隔离、启停/删除/异常退出、地址刷新及真实连接。**这只是后续职责方案，本轮未给它们下发新开发任务。**

现场前需：tailnet 归属与管理方式、学生身份绑定方式、实际公网入口/域名，以及管理凭据的受保护提供途径。凭据只在实际配置时写入受保护位置，不要求用户在聊天中发送。

参考：[Tailscale 容器参数](https://tailscale.com/docs/features/containers/docker/docker-params)、[自动注册凭据](https://tailscale.com/docs/features/access-control/auth-keys)、[用户态模式](https://tailscale.com/docs/concepts/userspace-networking)、[端口与出站连接](https://tailscale.com/docs/reference/faq/firewall-ports)、[Coder 网络要求](https://coder.com/docs/admin/networking/)。
