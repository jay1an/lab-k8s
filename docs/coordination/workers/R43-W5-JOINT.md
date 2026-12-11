# 发给 W5 · 小范围开放前联合验收

沿用现有 W5 工作树。**R43 固定验收版本 `3f4d42b3662eca92c9904c3fdab6892cb759f142`，取中央 `/home/jay1an/coder/development`。** `67e162af2687e6d4b1942ceab8c7ce1309273746` 是现网 R42 对照。先读固定版本的 `docs/reports/W1-R43.md`、`docs/reports/W3-R43.md` 和当前中央的 `docs/reports/COORDINATOR-R43-REVIEW.md`。报告里记录实际运行版本，使用 `deploy/platform/remote-tls/WIN-TEST.md` 和 `deploy/candidate-artifacts/workspace-egress-pilot/README.md` 的合流版操作单。复用隔离夹具、已有缓存和现场已采证据。实际启停、出站策略试点、证书操作由统筹和用户执行。

在固定版本执行以下目标检查。

```sh
sh -n deploy/platform/remote-tls/renewal-readonly.sh
sh -n deploy/platform/remote-tls/vps-8443.sh
python3 -m unittest discover -s deploy/workspace-egress -p 'test_*.py'
python3 deploy/candidate-artifacts/workspace-egress-pilot/test_render_egress.py
python3 deploy/candidate-artifacts/workspace-egress-pilot/test_render_pair.py
```

重点复测两策精确选择器和排除 CIDR、重复 workspace ID 与输出覆盖拒绝、同名策略碰撞与按 UID 回退判据。对 Windows 探针检查真实测试应用 URL、系统 TLS 校验和 VPN 关／开分开记录。需要校外设备、工作区操作或 sudo 才能取得的证据列为待现场，附需要统筹或用户执行的命令和判据。`.205` 直连、Kubernetes dry-run 和真实客户端结果分别记录。

1. 复跑 W1/W3 的目标用例。核对现场记录中的设备、网络位置、账号角色、工作区 UUID、构建 ID、Pod UID、模板版本、对应证据时间。验校内和真实校外 `win-test` 的新域解析、可信 TLS、登录和退出、网页终端命令及应用。桌面 VS Code 以远端窗口和文件读写为准。VPN 连通、已返回登录页和成功进入工作区各自记录。
2. 验普通成员 CPU 与标准 T4 的创建、停止和再启动。核对配置与实际分配、逐卡归属、释放前后账本、同一个人盘及 NAS 只读挂载。复用 R41 的借卡实卡证据，在新域检查「已释放」与基础卡保留的回归。共享 Runtime 自动停止仍关闭，报告中注明其上线范围。旧模板首次升级以真实试验构建为验收，缺获批对象时列为待现场。
3. 验两节点的受管开发出站、普通账号隔离、Coder 双向小文件传输。分别记录 `curl`、Git、pip、三种 Agent 的真实调用证据。核对 `nas-main` 上次成功备份时间与已有独立恢复证据，具体恢复仅使用试验卷。核对证书续期任务、可重复试验或明确的阻塞，以及规则撤除后的复测结果。

交付 `docs/reports/W5-R43.md`。用表格列出通过、失败、待现场和证据，并分别给出校内小范围开放、校外 VPN、工作区常态出网三项结论。失败项附最小复现和建议责任人，供统筹协调修正。对已经明确通过的历史用例优先引用对应证据。
