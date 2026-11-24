# 截图（第五轮，中文界面）

全部截图来自生产构建，经 CDP 驱动无头 Chromium（真实 390px 视口、可点击展开），
服务地址为回环 `127.0.0.1:4185`。

**所有截图都是 fixture 演示数据**：页面顶部有黄色“演示模式：合成数据”横幅。
节点、GPU 型号（含 A100 样例）、工作区与 URL 均为合成数据，不代表现网硬件。

| 文件 | 视口 | 内容 |
| --- | --- | --- |
| `01-overview.png` | 1440×1200 | 中文总览：额度、Home、资源池、授权 |
| `02-resources-summary.png` | 1440×1200 | 集群资源：计算汇总、来源状态、节点列表 |
| `03-resources-gpu.png` | 1440×1200 | 展开逐卡：T4 15 GiB 与 A100 80 GiB（混合型号），单卡显存不合并 |
| `03b-resources-zero-allocated.png` | 1440×1200 | 利用率 0% 但状态为“已分配”的 T4 |
| `04-resources-390.png` | 390×844 | 手机宽度资源页 |
| `05-resources-degraded.png` | 1440×1200 | 指标不可用、GPU 遥测过期；汇总用量为“未知” |
| `06-resources-unknown.png` | 1440×1200 | 分配统计未知，余量不显示 0 |
| `07-workspaces.png` | 1440×1100 | 我的工作区：运行中/已停止/启动中 |
| `08-workspace-connections.png` | 1440×1400 | 六种连接：直达、未配置、桌面 VS Code 交接、SSH 命令 |
| `09-workspace-stopped.png` | 1440×1200 | 停止的工作区：全部连接不可用，无假成功 |
| `10-workspace-unsafe.png` | 1440×1200 | 恶意 href 被拦截，不渲染为链接 |
| `11-admin-approvals.png` | 1440×1200 | 中文审批队列，自己的申请不可审批 |
| `12-storage.png` | 1440×1200 | 存储说明：Home、Scratch 未启用、公共数据、缓存 |
| `13-overview-390.png` | 390×844 | 手机宽度总览 |
| `14-workspace-connections-390.png` | 390×1044 | 手机宽度连接列表 |

说明：

- GPU 型号、CUDA 名称、Coder/JupyterLab/VS Code 等专名保留原文。
- 时间统一为新加坡时间（UTC+8），页面在汇总处标注。
- 混合 T4/A100 仅用于验证 UI 不会把等级标签当硬件；现网当前只有 T4，未开放的高性能池仍显示关闭。

## R5F 新增状态截图

| 文件 | 视口 | 内容 |
| --- | --- | --- |
| `15-resources-expired.png` | 1440×1200 | 来源自称 fresh 但已过有效期：显示“数据过期”，当前值与余量为“未知” |
| `16-resources-refresh-failed.png` | 1440×1200 | 过期后再刷新失败：保留历史横幅，来源全部标“数据过期”，不再出现“最新” |
| `17-workspaces-session-expired.png` | 1440×1200 | 刷新返回 401：清空旧工作区并进入“会话已过期” |
| `18-workspaces-stopped-after-refresh.png` | 1440×1200 | 刷新确认 stopped：徽标更新，旧的“打开”连接入口已清除 |

这些仍是 fixture 演示，仅用于复现失效状态；`scenario` 语义见门户 README。

## R6 环境与候选截图

| 文件 | 视口 | 内容 |
| --- | --- | --- |
| `19-review-banner.png` | 1440×1100 | 评审环境：账号、资源、工作区均为评审数据；页脚“接口已连接/评审环境” |
| `20-production-fixture-disabled.png` | 1440×900 | 正式构建收到 `?mode=fixture` 仍走真实接口，无演示账号/横幅 |
| `21-login-handoff.png` | 1200×800 | 无会话：中文会话过期页，链接官方 `/login?redirect=/lab/` |

`20` 的 API 是刻意不可达的静态预览，因此显示真实错误；它不是部署后的候选状态。

## R7 身份候选

| 文件 | 内容 |
| --- | --- |
| `22-identity-entry.png` | 真实 W2 handoff + 实际后端下的匿名中文入口（回环身份候选横幅、需要登录） |
| `23-identity-oidc-blocked.png` | 真实 OIDC 登录在 Coder 回调处被拒：合成用户 login type 为 password，非 oidc（W2 阻塞证据） |
