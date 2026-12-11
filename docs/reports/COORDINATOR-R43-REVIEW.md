# R43 小范围开放验收准备合流

2026-12-11 新加坡时间。固定验收版本 `3f4d42b3662eca92c9904c3fdab6892cb759f142`。W1 `24e6d7a` 合入为 `033f742`，W3 `15bfc49` 合入为 `f6598d8`。中央已有的 `deploy/workspace-egress/` 探针与 W3 副本相同，沿用原文件。

| 检查 | 结果 |
| --- | --- |
| 出站探针与渲染 | 探针 6 项、单工作区渲染、双工作区渲染均通过。双工作区检查了精确选择器、私网和元数据排除、重复实际工作区 UUID、整个 IPv4 排除以及输出文件冲突。 |
| Kubernetes API | 两个合成 workspace UUID 的策略均通过服务端 `create --dry-run=server`，回读时无 R43 策略。 |
| W1 探针 | 两个 shell 脚本语法通过。用 stub 核对 `dash` 下的 TCP 状态及 VPS 回环的 SNI，续期盘点只输出 cron 命中数量。 |
| 新域入口 | 控制节点连接 `.205:443`，使用主机名和系统信任访问门户、OIDC discovery，均返回 200。控制节点系统解析路径未取得新域 A 记录，`.205` 的 DNS 服务直接查询返回 `192.168.1.205`。 |

修正了 W1 的 `/bin/sh` TCP 探针误判、Windows 探针的 GET/TLS 判据和 cron 脱敏。W3 改用完整工作区 UUID 命名。联合窗口逐对象创建，记录 UID 后才能执行相应回退。生产策略保留原配置。

待现场包括 Windows PowerShell 与校外 VPN 完整访问、实际证书续期机制、首次启动旧版工作区、桌面 VS Code 远端文件读写、两节点出站和授权 Agent 调用。见 [W5 固定版本验收提示词](../coordination/workers/R43-W5-JOINT.md)。
