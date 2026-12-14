# R45 第十六次复审 · 2026-12-14

W3 周期采集与选主修复通过，基于 9051d7ac 至 7034a309 的增量合入中央 3c77b2e9。第十五次复审问题关闭，无需派工。仅本地合入，未发布。

## 复测

- 在 7034a309 和 3c77b2e9 各跑一次 scripts/review/r45/check.sh follower。租约由其他副本持有时，开关两组均读取一次租约，读取 desired-state 均为 0 次。此前开启时为 7 次。测试结束时的 deadline exceeded 来自 320 ms 限时退出。
- 合入时保留原 main_test.go 的 /validate 三种模式回归，将 W3 新增用例放入 observer_test.go。中央新增 TestObserverReelection，通过回环 Lease API 驱动 Elector 和同一观察器，验证启动、失租取消在途扫描、再次获租启动和退出。未模拟真实集群网络分区。
- Runtime 四包 go test -count=1 通过。cmd/lab-runtime 和 internal/homebackup 的 go test -race -count=5 通过。
- scripts/review/r45/verify-collector.sh 3c77b2e9 3c77b2e9 五组全通过，含临时 PostgreSQL、四种结果回放和 16 项门户测试。

## 现场边界

默认关闭。仅对试验 owner 观察既有备份结果。周期用命令行参数设置，停用时显式设置 --home-backup-observe-enabled=false 并重启。保持启用且清空范围会拒绝启动，已校正 README。

下一步由统筹核验试验账号与实际 PVC、PV、Longhorn 卷及任务标签、读取权限和 storage 身份。现场启用后需核对既有定时任务结果、Policy 与成员门户，并验证停用。此次未访问真实卷、触发备份或改动集群。
