# 2026-12-15 节点入群与控制节点网络复核

lab-control-02 在 192.168.1.206 加入 lab-gpu-cloud。机器 ID 和产品 UUID 与原三台不同。Ubuntu 24.04.5、Kubernetes v1.36.6、containerd 2.3.6、Calico v3.33.0。离线包和镜像在两端核对摘要，临时文件已清理。02 关闭 swap、配置内核转发和容器运行时，kubelet 与 containerd 已启用开机启动。原 fstab 和 hosts 保留于 02 的 /var/backups/lab-control-02-prejoin/。

02 的 /etc/hosts 将 lab-k8s-api 解析到 192.168.1.205。01 的 jay1an 账号添加 SSH 别名 lab-control-02 和已核对的主机公钥，未配置免密认证。临时入群令牌已撤销，SSH 会话已关闭。核验节点请求者、签名、主体、用途、主机名与内网 IP 后签发 kubelet 服务证书。

02 为普通 worker，注册即带 lab.example/reserved=pending:NoSchedule，另已 cordon。未添加 compute 标签，未扩展 etcd 或 Longhorn。未来确定用途后需同时审查保留污点与 cordon 状态。现场只运行 calico-node 和 kube-proxy，均 Ready。Calico、kube-proxy 各 4/4，Longhorn 仍为两台 T4。02 通过集群 DNS 查询和 API 服务 IP、控制面域名的 TLS 就绪检查，01 通过 API 代理访问 02 kubelet healthz。未运行用户工作负载，未重启主机。

01 的 enp1s0 为 10Gbps 全双工，地址短暂为 .235 后已通过 DHCP 恢复 .205，之后观察期间未再掉线。API 端点和 Calico 均为 .205。门户、IdP 发现端点、网盘状态均返回 HTTP 200。到 02、两台 T4 和 NAS 各 15 次 ping 无丢包。网卡累计 rx_dropped 在增长，CRC、接收错误、漏收和发送错误均为零，尚未定位丢弃原因。未改 01 的网络、路由或网关。两机均使用 DHCP，未验证路由器端地址保留。MAC 和接口见 deploy/platform/network-current.json。
