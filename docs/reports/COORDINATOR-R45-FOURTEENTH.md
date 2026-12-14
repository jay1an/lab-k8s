# R45 第十四次复审

2026-12-14，新加坡时间。W3 9051d7ac 通过验收，采集器合入中央 **042e46ed9e1a181e01bdcbf8f0bbf467aea1e3a2**。上轮三项返工关闭。未发布或启用实际采集，未访问真实账号、集群、NAS 或物理卷。

## 验收记录

- 在 W3 提交及中央合流版均复跑 collector、results、home、replay、joint，五组通过。中央另跑 homebackup、kube、controller、policy 四个 Go 包，均通过。
- 缩名匹配多个卷、绑定字段矛盾、列表缺失或 null 均不发送。唯一可信缩名成功，明确空数组只发送 unknown，列表 503 不发送。
- 增强 joint，采用模拟 Kubernetes 对象驱动 Collector.Scan，回环接收 HTTPReporter 的四份 POST，再将请求体逐一回放到 Policy 的 HTTP 测试服务。临时 PostgreSQL 16、成员查询及门户组件回放通过，备份页面 16 项通过。覆盖成功、失败、无新数据和未知，重新验证换盘和重复上报。原测试硬编码的另一用户 ID 与新夹具相同，已改为独立生成并重新验证。该测试没有直连现网，也没有让采集器持有真实服务凭据。

中央复跑命令：

```sh
cd /home/jay1an/coder/development
scripts/review/r45/verify-collector.sh 042e46ed 042e46ed
```

## 下一阶段可转发 W3 · Runtime 按需启动定时结果采集

沿用 /home/jay1an/coder/worktrees/w3-round6-joint 的 9051d7ac，中央 /home/jay1an/coder/development 固定 042e46ed。上一轮验收已通过。本项是新功能，可独立进行。当前 services/lab-runtime/internal/homebackup/collect.go 只由测试调用。请在 Runtime 实现默认关闭、可以限定试验 owner UUID 的周期观察入口。复用 cmd/lab-runtime/main.go 已有 storage 专用 URL 与凭据，不回退到 runtime 身份。显式开启且具备可信范围、完整绑定和 storage 配置时才采集。只对该范围已就绪且开启自动备份的 Home 观察；仅上报结果，不创建新任务、调整已有周期或触发备份。

在隔离测试中证明默认关闭零请求、配置不全拒绝启用、越界账号和手动模式跳过、匹配账号每轮最多上报一次、慢请求不重叠、关闭后退出、读失败不覆盖结果、409/503 不阻塞工作区启停和手动备份。保留现有控制器行为。提交后运行：

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
/home/jay1an/coder/development/scripts/review/r45/verify-collector.sh HEAD 042e46ed
(cd services/lab-runtime && GOPROXY=off go test -count=1 ./cmd/lab-runtime ./internal/homebackup ./internal/controller ./internal/policy)
```

交独立 SHA、开关和停用方法、测试结果及 docs/reports/W3-R45.md。仅用合成对象与回环服务，不修改部署、RBAC、集群或真实数据。真实试验卷的标签、定时结果与现场启用另由统筹核验。W1、W2、W4、W5 本轮无需返工。
