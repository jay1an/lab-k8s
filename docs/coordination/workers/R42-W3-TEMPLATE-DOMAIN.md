# 发给 W3 · 两套活动模板与现有工作区切换新域名

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint`。产品基线为中央 `/home/jay1an/coder/development` 的 `8e0c022`，从该版本取产品源码和部署工具。可与 W1、W2 同时开始。共同目标为 `coder.lab.apple1ab.site`、`idp.lab.apple1ab.site`、`*.apps.lab.apple1ab.site`，LAN 网关为 `192.168.1.205`。准备和测试在本地或隔离环境进行。真实模板发布、工作区启停、集群写入和用户文件操作由统筹在联合窗口执行。

中央最近实测 `lab-cpu-small`、`lab-gpu-t4` 的活动版本都传入旧 `coder_access_host`。`r22a/blush-mollusk-13` 的现有 Pod 仍带旧 Coder `hostAliases` 和 `lab-coder-ca` 挂载。可读中央 `target/prepare-policy-r41r-1d854ca.dvGuoUVX/checks/legacy-active-templates.json` 和 `legacy-readonly.json`。查 `deploy/coder-pilot/workspace/main.tf`、两套当前 profile、实际 Coder 版本变量与资源登记。活动版本 UUID 以现场只读 API 为准，历史文档 UUID 仅供参考。

1. 给原 CPU 和 T4 模板各准备一个新版本。模板 ID、镜像与环境版本、CPU/内存/GPU 参数及许可、个人盘绑定和 NAS 挂载保持原设置。落实新 Agent 下载和注册主机、工作区内的解析路径，并用镜像系统 CA 验证公开链。将旧私有 CA 从新版本的启用输入移除。明确旧 CA 挂载来源及仍引用的旧版本，列出会恢复旧引用的默认值、profile 和发布脚本。GPU 检查沿用现网规则，核对 Policy 模板及版本白名单接线。
2. 给 `r22a/blush-mollusk-13` 写出受控 Coder 升级步骤。记录现有 workspace ID、owner、模板／build、规格、PVC UID/PV 和 Agent 状态。确认数据保存后，按支持的原工作区更新流程停止，等 Pod 退出和 Policy 预留释放，再用新版本启动并等待 Agent 在线。核对原 workspace ID、个人盘和规格。如果官方流程或当前不可变参数阻断原地升级，交证据与备选步骤，由统筹决定下一次操作。现场范围是这一个现有工作区。盘点停止中的旧工作区，说明未来如何使用新版启动，以及哪些仍会依赖旧链路。
3. 验证两个模板可渲染、现有镜像信任新证书、切换构建不引入旧 Host/CA、错误模板版本仍会拒绝。列出切换前后对照与回退到原版本的做法。实机验收安排两套模板各验证一次首次启动，其中 T4 通过批准的测试身份核对 Agent、GPU 和停止归还。`blush-mollusk-13` 要验证个人盘已有测试标记可读、网页终端能实际执行命令、浏览器 VS Code 和桌面 VS Code 能打开同一工作区。

交 `docs/reports/W3-R42.md`、产品提交、两个模板与工作区迁移命令、对照测试和未实测项。需要等待 W2 确认公开入口/信任配置后才进入联合验收。保留旧活动版本作回退用，实际启用和退役由统筹执行。
