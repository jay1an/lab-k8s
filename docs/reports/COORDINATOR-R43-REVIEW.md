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

## W5 交付复核

收到的 `W5-R43.md` 标明固定产品 `3f4d42b3662eca92c9904c3fdab6892cb759f142`，引用的 W1、W3 合流提交与中央一致。报告未附可核验的原始试算日志，示例用的是缩写策略名。统筹从该 ref 重新导出源码，独立复现 6 项探针测试、两种渲染和两条策略的服务端试算，并按完整生成名称查回两条策略都不存在。证据为 `target/r43-live.BnD3iulQ/SOURCE_REF`、`review.log` 和 `pair-dry-run.json`。

W5 报告末尾引用的是 R42 联合窗口前的旧入口状态。当期两个活动模板与运行工作区已完成迁移，旧入口退役结果以 [R42 现场记录](COORDINATOR-R42-LIVE.md) 为准。W5 对控制节点 IdP 路径的 403 仅说明握手通过。统筹使用 OIDC discovery 正式路径复测，主站和 IdP 均返回 HTTP 200、TLS 校验通过。校外访问需取得真实的 VPN 关／开对照。

## CPU 工作区出网实测

2026-12-11，`r22a/blush-mollusk-13` 在 `lab-t4-02` 保持原 Pod UID。首轮串行基线因累积网络等待触及外层 100 秒上限，当时尚未创建策略。随后沿用固定版探针的隔离环境和下载目标，将独立请求改为并行小样本，在同一 Pod 完成三阶段对照。临时策略仅命中这个受管 Pod，放行公网 IPv4 TCP 443，由实际创建的 UID 回收。

| 检查 | 放行前 | 放行期间 | 撤回后 |
| --- | --- | --- | --- |
| `curl` 下载 | 超时 | 成功，577 B | 超时 |
| Git 浅克隆 | 超时 | 成功 | 超时 |
| pip 下载 `six` | 超时 | 成功，11,053 B | 超时 |

放行期间 OpenAI 超时，Anthropic 和 DeepSeek 的匿名请求分别为 403 和 401，实际账号调用仍待验。在放行前及放行期间，NAS HTTPS/NFS、Kubernetes API 和元数据地址的测试连接均超时，已有 `/datasets`、`/models` 继续为只读挂载。回收后 Policy UID/spec 与基线一致，试点对象查询为空。出网试点期间唯一运行的用户工作区是这台 CPU Pod，GPU 和另一账号的实流量对照待现场。

现场证据位于 `target/r43-live.BnD3iulQ/`，重点为 `cpu-field-summary.json`、`cpu-policy-created.json` 和 `cpu-cleanup.json`。

## Windows VPN 和网页应用实测

用户回传 `win-test` 的 VPN 开关对照。VPN 开启时三个名称均解析到 `192.168.1.205`，curl 退出码均为 0，证书校验通过。门户与 OIDC discovery 返回 200，通配测试名 `check.apps.lab.apple1ab.site` 返回预期的 Coder 400。VPN 关闭时三个名称均解析失败，curl 退出码为 6。`100.64.0.1:443` 在两次测试均返回 `False`，该项记录为单独的 TCP 探测结果。门户实测的 HTTPS 终点是 `192.168.1.205:443`。

`r22b` 登录后，在网页终端和 VS Code Web 的终端分别执行 `pwd`，均返回 `/home/r22b`。控制节点按工作区 ID `cf2f15ee-188d-4403-89c8-5fd185e9aad0` 读回同一 Pod 在 `lab-t4-01` 运行。VPN 开启后的门户、登录、工作区终端和 VS Code Web 应用均通过本次测试。

## GPU 工作区出网与隔离实测

通过 `r22b` 的基础额度在 `lab-t4-02` 启动独立单卡工作区，以活动标准 T4 模板实际运行 CUDA。使用固定 R43 渲染器，仅创建命中该 GPU 工作区的 IPv4 TCP 443 试点策略。`r22a` 已运行的 CPU 工作区作为另一账号对照，两边使用同一组直接出网探针。GPU 放行前、撤回后均为超时，放行期间 `curl` 下载 577 B、Git 浅克隆和 pip 下载 `six`（11,053 B）均成功。另一账号的三项出网检查在三个阶段均超时。两边 Pod UID 在对照期间保持。

GPU 镜像内的 `dsh` 和 `headless` 入口可用，放行期间 DeepSeek 匿名请求返回 401。实际模型调用需要用户授权的测试 API Key。按用户要求，Codex 和 Claude Code 的代理调用暂缓。试点策略按 UID 撤回，两个命名空间原 NetworkPolicy 的 UID/spec 与基线一致。本次新建工作区已删除，T4 预留已释放，原 Home PVC UID 保持。证据位于 `target/r43-gpu-field.2jcJk8et/field-summary.json`、`dsh-cli-check.json` 和 `workspace-retired.json`。

## 内测开放判断

现有能力可支持 2 至 3 名受邀同学先在内网试用 CPU、基础额度内的标准 T4、网页工作区和个人盘。先用一名新普通成员走完账号、Home、额度、首个工作区及停机释放。扩大校外成员范围前，为学生 VPN 角色核验只可访问批准的入口，控制节点当前仍宣告 `192.168.1.0/24`。工作区受管出网应成为可撤销的独立权限。共享 Runtime 的临时 GPU 到期回收仍保持试点范围。扩大试用前要核对站点证书自动续期与 Policy 只读凭据轮换。个人盘当前为单副本 RWX，备份时效应以 NAS 上一次成功记录为准。
