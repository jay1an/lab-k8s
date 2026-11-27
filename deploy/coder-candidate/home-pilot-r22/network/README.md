# R26 开发网络准备（默认只读，不 apply）

## 现状与边界

当前 Calico IPPool `172.20.0.0/16`、VXLAN Always、natOutgoing=true；Pod IP 会随重建变化，
不能写进永久策略。现有每用户 Kubernetes NetworkPolicy 默认只允许同 owner TCP、DNS、
Coder 3000、`192.168.1.205:443`；标准 Kubernetes NetworkPolicy 没有 ICMP 字段。
本目录用 **Calico `projectcalico.org/v3 NetworkPolicy`** 增补试点能力，不修改/删除现有
默认拒绝，不安装 Calico 插件，不写第 3 者 CR；实际 apply 留统筹。

## 配置

`r26-example.json` 只使用两个真实试点 owner（A `0afadefb…`、B `f3377b60…`）、
dev host `192.168.1.5` 和显式端口 22；公网只开 TCP 80/443/9418。STUN 默认关闭。
`r26_network_render.py --config <real-config.json>` 只读渲染，拒绝：缺/重复/非法 owner、
非精确 IPv4、空公网列表、受限端口（2049/5432/3306/6443/6379/3000）、非整数端口。

```sh
python3 r26_network_render.py --config r26-example.json > rendered-example.yaml
python3 test_render.py
```

## 渲染内容（每个试点 owner 一份）

- ingress/egress 仅两个 owner 的 `app == "coder-workspace"` Pod 之间 **ICMP echo/reply**
  （type 8/0）；不开放两 owner 间 TCP/UDP 业务端口；不同 owner 仍隔离。
- `192.168.1.5/32` 双向 ICMP；显式配置的 dev host TCP/UDP 端口（示例 22，按实际修改）。
- 同 owner UDP 双向（ingress+egress；现有 Kubernetes 策略只允许同 owner TCP）；不扩大到其它 owner。
- 公网 TCP 80/443/9418，目标 `notNets` 排除 10/8、172.16/12、192.168/16、169.254/16、
  127/8；不包含 NFS/Postgres/API/DB 端口，不出现 `0.0.0.0/0` 裸放行。
- 可选 STUN UDP 3478/19302 仅公网（默认关闭）；保留 DERP 兜底，不保证 NAT 下直连。

## 与现有策略的顺序/作用域

Calico NetworkPolicy 与现有 Kubernetes NetworkPolicy 同时生效，交集/优先级必须现场用
`kubectl --dry-run=server`、Calico policy 查看和 A/B 实际探测确认；若现有 deny 先于新
allow，不能用关闭默认拒绝解决，应由统筹按 Calico tier/order 评估。**禁止**用全 PodCIDR/
全协议替代本策略，禁止给 Runtime 集群通配权限。

## 现场联合验证（不在 worker 执行）

1. 标记并确认 A/B namespace `lab.example/owner-id` 精确匹配；策略 selector 不落到旧用户/
   基础设施 namespace。
2. A↔B 无特权 `ping` 正例；A/B 到第三 owner 或任一业务端口的负例；同 owner TCP/UDP
   正例；DNS/Coder/存储路径保持。
3. dev host 双向 ICMP、显式端口；从 Pod 访问 GitHub/HF/USTC 的 443/9418 正例；访问
   192.168.1.5 未列端口、私有 DB/NFS/API 的负例。
4. `coder ping`/Agent 连接保留 DERP 后备；STUN 开启前后分别记录，不能仅凭 ping 宣称 P2P。
5. natOutgoing 可能把 Pod 发起连接源 IP 改为节点 IP；PC→Pod 双向需要三层回程路由+防火墙。
   如没有回程路由，只说明出站可用，不能宣称双向。

## VPN

不把 VPN 安装进每个用户 Pod。见 `VPN-GATEWAY.md`：受管 Linux 网关/旁路、设备组网 IP、
Pod 子网路由和防火墙四项缺一不可；Oray 官方对 Windows/mac 集成与 Linux 网关能力的说明
仍需单独核实，不能假设可用。VPN 配置本轮不 apply。
