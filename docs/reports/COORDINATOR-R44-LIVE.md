# R44 校内普通成员现场验收

2026-12-12（新加坡时间）。现场验收通过。

W5 报告对应固定版本 `9c6e3442734a562943e4ab850f28c735767dbcaf`。W2 开通脚本和 W3 准入补丁与固定版本一致。本轮复核了 W5 引用的 4 个服务端试算和配置回读，并在实际成员 UUID 上重新试算后应用。

## 登录与个人盘

- 新建独立普通验收账号 `r44qaabf396`。用现网 Keycloak 完成 Coder OIDC 登录，Coder 与 Lab Policy 返回同一个成员 UUID，管理员接口返回 403。
- 准入作用域只追加该成员，Runtime 就绪。额度为 1 vCPU、2 GiB 内存、1 个工作区，GPU 与 Scratch 均为 0。
- Policy 个人盘状态为 READY，Kubernetes 1 GiB RWX Longhorn PVC 已 Bound，备份目标登记为 `nas-main`。本轮验证个人盘持久化，新卷备份留待单独验收。

## CPU 启停与跨节点读回

- 用普通成员登录创建 `r44-cpu-check`。首次启动落到 `lab-t4-01`，Pod 实际限制和 Policy 已用均为 1 vCPU、2 GiB、0 张 GPU。在官方网页终端以该成员身份向 `/home/r44qaabf396` 写入测试文件。
- 首次停止作业成功，Pod 退出，CPU、内存和工作区占用及预留都归零。
- 再次启动落到 `lab-t4-02`，构建 ID 和 Pod UID 更新，个人盘 PVC UID 保持一致。官方网页终端成功读回原文件。
- 最终停止后无试验 Pod，CPU、内存和工作区占用及预留均为 0，两条启动预留均为 `RELEASED`。保留验收账号、已停止工作区和 Bound PVC。原有 2 个工作区 Pod 和 7 个 PVC 已按基线核对。

证据目录为 `target/r44-live.LoLYK9Ot/evidence/`。`home-ready.json` 记录 PVC 和容量，`first-start.json`、`first-stop.json`、`restart.json` 和 `trial-result.json` 记录完整启停过程。

## 高级 GPU 核对

两台计算节点各有 2 张 Tesla T4，现网仅登记标准 GPU。普通成员的 Policy 响应中，标准池开放，高级池关闭并提示「暂无已登记的高级 GPU」。本轮复跑了 3 项 Policy 规则、4 项隔离 PostgreSQL 回归和门户关闭状态用例，覆盖等级、跨池额度、型号匹配和未开放状态。

高级 GPU 的授权、型号兼容与到期回收可继续用隔离数据验收。接入实际高级卡后，再验证设备自动识别、对应镜像与 CUDA、单卡和可用的多卡调度，以及到期停止和实际归还。

## R45 交接

Nextcloud 的现有 HTTP 健康检查返回 34.0.6，维护模式关闭。内网 DNS 已将 `cloud.lab.apple1ab.site` 解析到 `192.168.1.205`，该主机名的 HTTPS 握手仍失败。R44 收口后先发 W1/W2，W4 等入口和角色契约，W5 等合流固定版本。[R45 派工](../coordination/workers/R45-NEXTCLOUD-SSO.md)
