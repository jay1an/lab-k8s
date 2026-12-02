# R32H：新监控模板已发布，现有工作区保持运行

2026-12-02，新加坡时间。

## 已发布

- 同一模板 `68050cc3-94a0-4f31-95ba-8cefacb957fd`。
- 原 active `69d92772-2fa8-496f-a95a-18ea5884b67e`。
- 新 active **`9d821070-0147-4519-b58e-527049e8a7cd`**，冻结模块源码 `c9ec61c0f66514e2df8332e43285c04285b06d14`。
- 独立包 `target/prepare-template-r32`：先官方导入 succeeded、确认未激活，再校验原变量完全相同/五个参数保持并激活。
- 操作入口 `deploy/coder-candidate/home-pilot-r22/operator/workspace_template_r32.py`，prepare/activate 均退出 0。

这次只有模板源码更新：安装 monitor/status、登录 PATH helper 和入口。没有镜像构建/下载/导入、控制服务/门户/网关/NAS/数据库迁移或公网/Tailscale 配置。

## 验收依据

1. 原中央 10 项监控/实际安装目标与 6 个工具目标已在 R32G 通过，profile/startup/fmt/validate 通过。
2. W5 原交付已原样提交保存。它的 6/1 安装结果中，唯一失败用例显式去掉了模板已有的 Agent 前置 PATH。统筹按真实模板启动环境补测 4/4，包含非登录发现、原样 metadata JSON 和故意省略 bootstrap 的失败负对照，无需产品返工。详情 `COORDINATOR-R32H-READY.md`。
3. 当前真实 CPU 镜像只读导入 curses/_curses 成功：Python 3.13.5、`/opt/jupyterlab/bin/python3`、ncurses 6.5。使用 `-B`，未安装文件或写用户 profile/Home。
4. 正常成员 OIDC 会话实际 GET 新 active 模板及本人工作区，身份与角色核对通过，工作区仍 running、原 build 不变。

## 保持结果

发布前后完整比对 **24 份 PVC UID/spec、ResourceQuota spec、所有活动 workspace Pod UID/node/image/resources**，完全相同。当前只有 1 个活动工作区。

r22b / harlequin-caribou-9：

- workspace `f3b80609-5828-4b28-9511-20cc3bf20536`；
- build 仍 `e212f7da-54a0-48a0-a5d7-66cb0795e8e2`；
- Pod UID 仍 `5e56f3ae-ab99-42df-adcf-f699c86158c2`；
- 仍用旧版本 `69d92772…`，正常 API 已显示 `outdated=true`，不是本轮自动重启失败。

操作包证据：`before.json`、`template/{created,prepared,activated}.json`、`evidence/member-check.json`。不在 Git 中存放这些私有数据或真实会话。

## 用户下一步与边界

保存工作/必要 checkpoint 后，由用户在 Coder **停止 → 更新模板 → 启动**，再运行 `workspace-status` 查看交互界面；`q` 退出，`--format text` 可用多行文本。未分配 GPU 的工作区显示未分配；真实 GPU 正例仍待对应工作区验收。

没有进入当前工作区安装新工具，也没有自动更新或重启它。新 TUI 在更新后的真实工作区上的最终交互验收仍待用户操作；不把宿主 PTY/合成 GPU 或解释器导入当成全部现场验收完成。

所有 worker 本轮暂无新任务，不再发 W3/W5 新一轮或重复导入/激活旧包。小轮仅本地提交，暂不推远端。LAN 继续用 Coder；校外可选 Tailscale 仍在方案阶段，不成为本地功能依赖。
