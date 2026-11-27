# 开发网络 VPN 网关方案（评估/准备，不安装）

目标：让用户设备/受管网关访问两个试点 owner 的 Pod 开发端口，同时不把 VPN 装入每个 Pod。

## 推荐拓扑

1. **受管 Linux 网关/旁路**：一台受控 Linux 主机加入蒲公英/设备组网，获得一个设备组网 IP；
   该主机同时有一条到 Calico Pod 子网（实际分配块以 Calico IPAM 为准，不是 Node.spec.podCIDR）
   的可路由路径。
2. 网关对设备组网侧发布/转发 **仅试点 Pod IP/端口**；对 Pod 侧仅允许试点 owner 的
   workspace selector/namespace，不发布整个 172.20.0.0/16、不转发 Home/NFS/API/DB。
3. 防火墙双向：设备组网 → 网关 → Pod 目标端口；Pod 回程 → 网关 → 设备组网；natOutgoing
   可能改变源 IP，需 conntrack/回程路由验证。
4. 设备侧安装/登录蒲公英由用户完成；Pod 不装 VPN 客户端、不加 NET_ADMIN/privileged。

## 必需输入

- 蒲公英/设备组网的实际网段、网关设备 IP、Linux 网关是否被官方支持及授权；
- Calico 实际分配给两个试点 workspace 的 Pod IP/块及是否会漂移；
- 允许的端口列表（默认仅显式 dev 端口，不含 22 管理面/DB/NFS）；
- 回程路由设备（交换机/路由器/网关）和防火墙策略 owner；
- DNS/域名入口与 CA 仍走现有 Coder 公共 HTTPS，不改为 Pod IP 直连。

## Linux 网关可行性

官方页面（2026-11-23）描述 Windows/mac 客户端集成蒲公英组网；Linux 网关/旁路是否能作为
设备组网成员并转发任意子网需要单独核实（版本、授权、内核转发、NAT/防火墙）。在核实前：

- 不把“Windows/mac 可用”当作 Linux 网关已可用；
- 不承诺 NAT 下 P2P 永远直连；DERP 中继保留；
- 不申请节点路由/网络插件写权限；实际配置由统筹+用户现场完成。

## 验证（现场）

设备组网 IP → Linux 网关 → A/B 显式端口正例；非试点 Pod/端口、NFS/DB/API 负例；网关重启
和 Pod 重建后路由/防火墙仍正确；记录源 IP 是否被 natOutgoing 改写。
