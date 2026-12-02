# R32 统筹验收：暂不发布，原 W1/W3 定点修订

2026-12-02，新加坡时间。用户告知 W1/W3 完成，并询问工作区能否使用 Tailscale。统筹只读审查及合成定向试验，未合入本轮产品、部署、导镜像或改真实用户配置。

## 交付与已过

- W1 `bd64b05`，`docs/reports/W1-R32.md`；新增 monitor 和 PTY 测试。
- W3 产品 `39b6dd7`、报告 `c274b2b`，`docs/reports/W3-R32.md`；安装两文件与登录 PATH helper。
- 统筹复跑 W1 原 4 个 monitor 测试、R31 原 7 个 status 测试通过；W3 原 profile 测试及 startup checker 通过。它们没有覆盖真实模板启动脚本和下面的连续采样接线。

## 实际阻断

新增 `scripts/review/r32-monitor-review.py`，仅用自己的临时目录、短时 CPU 子进程、假 GPU、实际 Terraform 表达式渲染和无用户数据的 profile。结果写 `target/review-r32-monitor/review.json`：8 个新增目标均复现失败，不代表此前全部功能失败。

| 责任 | 新目标 | 实际证据 |
| --- | --- | --- |
| W1 | 连续进程 CPU | 子进程增加 34 ticks，`collect()` 仍算 0%；重置 LAST 后才取 previous，丢掉前帧 |
| W1 | GPU 可见性不符 | 预期 1 卡、工具返回 2 卡；text 把 `GPU-other` 等详情照样输出，TUI 同路径也直接循环 |
| W1 | GPU 不可用语义 | `unavailable` 且空列表仍写“未分配 GPU” |
| W1 | TUI GPU 利用率 | 实际渲染函数显示型号/显存，但缺少已采集的 47% 利用率与对应条形图 |
| W1 | 未知内存上限 | `status=unknown` 被渲染成“无上限” |
| W1 | watch 兼容 | 新入口不接受原 `--period`，且不带 period 的 `--watch --format json` 直接输出一帧退出 |
| W3 | 真正模板安装 | Terraform 真实渲染后交 `/bin/sh` 执行：wrapper 为 0664、没有创建 profile，wrapper 吞进后续 heredoc 标记和安装命令 |
| W3 | 镜像 PATH 重设 | 合成复现已知镜像 `/etc/profile` 重设后，helper 只恢复 CLI bin，`/opt/node/bin`、`/opt/jupyterlab/bin` 均丢失 |

W3 的 heredoc 收尾 `WORKSPACE_STATUS_WRAPPER` 带空格；插值后的脚本中其它文件内容/收尾位于第 0 列，Terraform 的 heredoc 缩进处理没有移除这四个空格。shell 将余下内容吸入 wrapper，退出码仍为 0。仅 fmt、validate、检查文件名或手工制作 wrapper 都不能证明实际安装成功。本试验只把安装路径换成自有临时路径，未向真实 `/tmp/coder-bin` 写入。

GPU mismatch 在原 JSON 采样中是供上层判断的状态与原始数据；本轮要求修新用户界面的展示过滤，不借机重写已冻结 JSON 字段及旧数学。真实 GPU 正例仍待现场，不以假卡试验代替。

## 下一步

只给原 W1/W3 R32F 提示词，可同时发：W1 修采样/UI，W3 先修实际安装和 PATH；W3 最后等待 W1 新成品，逐字同步并验证真实生成脚本。两者通过统筹短复测后再冻结并给原 W5 本轮短验。W2/W4 无新任务，不开新 worker、不重跑旧矩阵/SHA。

当前 B Pod 只读核实 UID `5e56f3ae-ab99-42df-adcf-f699c86158c2` 未变，仍 Running 于 lab-t4-02，8 CPU/16 GiB/无 GPU。未进入/启停用户工作区、修改 profile/Home、改真实库/NAS/网关。小轮仅本地提交，远端大进展保存点仍 `17fc6b1`。

## Tailscale 评估

可做，但当前普通工作区是非 root、只读根、drop ALL，准入不接受新增 NET_ADMIN，不能直接使用普通宿主机安装/内核 VPN 方式。Tailscale 官方提供不依赖 TUN 的用户态代理模式；这不等于普通 ping 或所有程序自动获得 VPN 路由，直接 SSH 还需要单独的服务入口配置。若为远程使用门户、终端/VS Code，建议先由实验室统一 VPN 入口接入 Coder，保留现有身份授权；若要求工作区单独加入 tailnet，再设计可选用户态入口与每工作区独立状态/退出回收，不能把密钥烘焙进共享镜像。本轮仅调研，未安装或变更网络。

来源：[Tailscale 用户态模式](https://tailscale.com/docs/concepts/userspace-networking)、[容器参数](https://tailscale.com/docs/features/containers/docker/docker-params)、[子网路由器](https://tailscale.com/docs/features/subnet-routers)。
