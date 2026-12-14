# R45 第十五次复审 · 2026-12-14

W3 功能 9f1c3038、报告 6a4ec4f7。暂不合入周期入口，保留中央采集器 042e46ed。未发布。

五组 collector、results、home、replay、joint 复跑通过，包含门户 16 项用例。cmd/lab-runtime、internal/homebackup、internal/controller、internal/policy 四包离线测试通过。原测试验证单个 Loop 串行执行，未模拟两个副本之间的选主。

deploy/lab-runtime/deployment.yaml 第 10、57 行配置两个 all 副本。W3 的 cmd/lab-runtime/main.go 第 125–144 行直接用进程上下文启动采集，第 192 行才创建选主器。新增 scripts/review/r45/check.sh follower 6a4ec4f7 在临时归档注入回环 API、配置和退出时间，保留真实启动和选主逻辑。租约一直由 other 持有，320 ms 内两组均读取租约一次。关闭时 desired-state 读取 0 次，开启且周期 50 ms 时读取 7 次，预期 0 次。空用户列表只证明备用副本也在扫描，有重复上报风险，未实测重复写入或触发备份。

## 可直接转发 W3 · 周期观察跟随选主

在 /home/jay1an/coder/worktrees/w3-round6-joint 从 6a4ec4f7 继续。无需等待其他 worker。中央 /home/jay1an/coder/development 的 docs/reports/COORDINATOR-R45-FIFTEENTH.md 和 scripts/review/r45/follower_test.go.txt 已复现双副本下未持有租约仍轮询的问题。只修复这一个启动与退出问题。保留启动时配置校验，将已启用的观察循环放入现有 runLeader 回调，使用当次租约上下文并随失租取消，不能阻塞 ctrl.Run。兼容 expiry 启用和关闭，保持默认关闭、owner 范围、storage 凭据、控制器和手动备份行为。补隔离测试证明获得租约开始、失租停止、重新获得后只有一个循环。仅合成数据与回环服务，勿改部署、RBAC 或真实数据。提交后执行以下命令，交独立 SHA、测试结果及更新的 docs/reports/W3-R45.md。

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/tools/bin:$PATH
qa=/home/jay1an/coder/development/scripts/review/r45
"$qa/check.sh" follower HEAD
"$qa/verify-collector.sh" HEAD 042e46ed
(cd services/lab-runtime && GOPROXY=off go test -count=1 ./cmd/lab-runtime ./internal/homebackup ./internal/controller ./internal/policy)
```
