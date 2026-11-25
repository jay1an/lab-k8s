# 2026-11-25 新局域网现场修复

用户明确要求修复更换网络后的集群。本次已实际修复，未重建集群、数据库或用户卷，未重新下载镜像，也未新增 worker。当前地址和 MAC 以 deploy/platform/network-current.json 为准。

| 节点 | 新地址 | 接口 | 实测链路 |
| --- | --- | --- | --- |
| lab-control-01 | 192.168.1.205 | enp2s0 | 1Gbps，全双工 |
| lab-t4-01 | 192.168.1.210 | ens11np0 | 25Gbps，全双工 |
| lab-t4-02 | 192.168.1.211 | ens11np0 | 25Gbps，全双工 |

## 原因及处理

- etcd 原监听 10.0.0.179:2380，启动直接报 cannot assign requested address，API 随之不可用。修改现有静态 Pod 配置、kubeadm 初始化配置、三节点 hosts/node-ip 和控制组件 kubeconfig；沿用原 CA，仅重签 API/etcd server/peer 叶证书。etcd 原 member c4d1c41012ad3fc0 的 peer URL 改为 https://192.168.1.205:2380，原数据目录及集群身份保留。
- 重启读取旧 kubeconfig 的 controller-manager/scheduler，并重建三个 Calico node Pod，使自动检测使用新 NodeInternalIP。未改变 Pod CIDR 172.20.0.0/16、Service CIDR 172.21.0.0/16 或网卡默认路由。
- 旧 kubelet serving 证书不包含新 IP，metrics-server TLS 验证失败。逐项核对三份待处理 CSR 的请求者、签发用途、Subject、DNS 与新 IP SAN 后批准，新 serving 证书自动加载；未关闭 TLS 校验。
- 更新活动平台的 Deployment hostAliases、NetworkPolicy、kubeadm ConfigMap、Longhorn 默认资源/备份地址及 Caddy 监听和 LAN 来源规则。新备份地址 nfs://192.168.1.205:/data/lab-longhorn-backup。历史退役命名空间未复活。
- 更新真实 NFS 导出白名单与存储执行器地址。NFS 监听所有 IPv4 地址，但专用 nftables 仅允许两台计算节点新 IP 到 192.168.1.205/旧兼容地址的 TCP 2049，其他访问仍拒绝；未放宽为整个 LAN 或开放普通 Pod 直连。

## 旧 Home 的兼容方式

保留的 Bound NFS CSI PV 的 volumeAttributes.server 仍为 10.0.0.179，此字段属于不可变卷源。本次不删除重建 PV/PVC：

- control 启用 lab-nas-legacy-address.service，在 lo 保留 10.0.0.179/32。
- 两 compute 启用 lab-nas-legacy-route.service，将此单一 /32 地址经 192.168.1.205 路由到临时 NAS。
- 两 unit 已 enable，重启后生效；对应源码在 deploy/platform/network-recovery/。
- 这是旧卷兼容地址，不是 Kubernetes 新节点地址。两端均已实际以新/旧 NAS 地址只读挂载原 Home，用 UID/GID 10001 成功读取；临时挂载已卸载。旧卷不再引用此地址之前，不要删除这两个兼容 unit。

## 验证结果

- 三节点 Ready 且可调度，显示三个新地址。
- 57 个活动 Pod 全部 Ready，其中 Longhorn 26 个；历史 Completed Pod 不视为故障。
- 两计算节点均可读取两张 Tesla T4，驱动 580.178.04，每卡 15360MiB，Kubernetes allocatable 各2。
- metrics APIService Available=True，kubectl top nodes 已返回三节点 CPU/内存指标。
- Longhorn BackupTarget available=true；两测试卷及用户 Home PVC 保留。
- 正常验证现有候选 CA：门户 /lab/、identity-config.json、Policy meta、OIDC discovery、Coder healthz 均200；未使用忽略 TLS。
- 源码 NFS 主机脚本/相应测试、网络清单和关机入口已更新到新地址；16 项已有针对性测试通过，关机入口语法检查通过。

现场证据：target/network-repair-20261125/{cluster-patches.json,csr-approved.json,public-https.json,final-state.json}。修复脚本保存在 scripts/operations/network-repair-20261125/；仅为本次既有集群修复使用，不是初始化或重建入口。旧证书和原主机配置仅保留小份于各节点 /root/lab-network-repair-20261125，不导出私钥。

## 用户侧和下一步

- Mac 的 coder-candidate.lab.internal、idp-candidate.lab.internal 及应用通配域名 *.apps.coder-candidate.lab.internal 应解析到 192.168.1.205。原候选 CA 沿用，无需因改 IP 重装 CA。
- 若 Mac 使用 hosts，将原 10.0.0.179 的候选域名记录改为 192.168.1.205；通配应用域名需要 DNS 支持，hosts 不支持通配符。
- 建议路由器按三个 MAC 保留当前 DHCP 地址，避免再次自动变址。
- R21U 业务进度保持：真实用户 Longhorn Home 初始化/门户申请备份权限尚待下一轮，不把网络恢复写成这些功能已验收。此前强制停止的 CPU 工作区未代用户启动；需要时按停机交接经 Coder 正常 stop/start。
- 原 ZIP 是先前导出的时间点，仍在 /home/jay1an/coder/exports/；未传至 Mac。本次修复以当前源码和本报告为准。

参考：[kubeadm 重新配置](https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-reconfigure/)、[kubelet serving 证书审批](https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-certs/)、[Calico IP 自动检测](https://docs.tigera.io/calico/latest/networking/ipam/ip-autodetection)。
