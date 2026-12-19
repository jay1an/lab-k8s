# R50 部署预检与跨节点网络验证

2026-12-19，基于 c32f1400。结论为网络方案可行，正式接入尚有缺口。本轮未安装镜像、切换模板、变更正式网络规则、写学生卷或启用备份任务。

## 实测

- bash scripts/review/r50/build-dav.sh 用本机 Go 缓存和 scratch 离线构建。两次独立构建的 Linux amd64 OCI 清单均为 sha256:041b5ec5e5b01a5aab0e0828541930a0f830d1896c3deb6e9bf855cd0b7149a3。核对镜像入口、用户、层和二进制字节。后续代码变更需重建。
- 正式 cloud-0 使用 ClusterFirst，解析 kubernetes.default.svc.cluster.local. 返回输入名称，当前策略只放行到网关的 HTTPS，未放行 DNS。未改其配置。
- 试验 ex50-3e88d36e7b。在 lab-cloud 使用现网 app 同款 PHP 镜像，新建独立标签的非特权无凭据、无生产挂载测试 Pod，调度在 02。目标为测试命名空间计算节点上的 DAV，使用真实 Longhorn 子挂载和候选二进制。通过 ClusterIP 及临时服务名证书访问 /healthz，无端口转发。DAV 通过测试容器注入二进制，未以正式镜像创建 Deployment。
- PHP cURL 默认拒绝时指定 IP 超时 28。精确放行两端 TCP 8443 后指定 IP 且校验证书返回 200，服务名仍超时 28。再仅向 kube-system 的 k8s-app=kube-dns 放行 UDP/TCP 53，未信任测试 CA 时错误 60，指定测试 CA 后服务名请求 200。测试显式直连，无 Nextcloud 正式代理或 Files External 验证。
- 复测使用 scripts/operations/exchange_trial.py 管理新试验卷，在独立终端运行 python3 -IBu scripts/operations/exchange_trial_network.py 传入试验 JSON 和构建目录下 context/bin/exchange-dav。退出后按双节点试验流程创建同名 .done 并检查释放。仅限授权现场。
- 试验 Pod、网络策略、Service、临时存储类、两块 PV 和 Longhorn 卷均已清理，旧测试 PVC 保留。正式网盘 4/4、两个工作区 1/1，四份 home 备份均在 30 小时内。

## 上线前缺口

1. 集群 lab-runtime-static-pod 和 lab-runtime-static-workload 为 Deny，显式要求 lab.example/role=compute。W1 初始化 Pod 和 W4 模板均缺少 nodeSelector，前者还缺临时盘资源声明。现有验收只验证了局部 DAV handler。
2. Runtime 的 handler 仅分流 DAV 与 home-init，没有交换卷初始化路径。现网运行时未配置交换区发布者，候选发布账号与专用存储类均未安装。现有 runtime webhook 不含 PVC/PV。reviewExchangeVolume 先按 exchange- 前缀过滤，会漏掉实测 pvc- 动态 PV。必须组合验证准入、最小权限、实际控制器身份、调度绑定和清理行为。
3. 现有 W4 生成清单仍用占位摘要且只含 8443 出站。需要独立信任安装、限定代理例外和 DNS。正式网盘和受控发布链路验证之前保持关闭。
4. 交换区日备仍为禁用样例。需建立真实停写或快照证明、独立密钥与恢复演练、目标挂载检查和告警。原 home 定时任务不覆盖新卷。

[共同接口](../coordination/workers/r50-exchange-05/README.md)及 W1、W3、W4 三份任务已就绪。W2 保持不变。
