# R42 新域名模板发布与工作区迁移

2026-12-11 新加坡时间。W5 报告对应固定版本 `b18b35646f4b8e975b48034d26fb8be635aaef1a`，离线验收通过。现场证据位于 `target/prepare-r42-window.t2AuS33L/checks/`。

## 实际模板版本

| 模板 | 原活动版本 | 新活动版本 | 实际来源 |
| --- | --- | --- | --- |
| `lab-cpu-small` | `9d821070-0147-4519-b58e-527049e8a7cd` | `28edbfaf-bc09-44ac-8611-8ad4d84d432d` | 固定 R42 归档 |
| `lab-gpu-t4` | `f2a85a93-8470-45fc-b038-b0ac1d83bcec` | `28c86232-05e0-49d3-89a7-5e6ac77e898f` | 复用原活动版本的官方 Coder 源文件 |

在 Coder 2.38.7 实机中核对，CLI 支持 `coder templates push --activate=false --variables-file`，没有旧操作单示例的 `templates versions create` 命令。现场使用已经验证的官方上传、非活动版本导入和提升版本 API。

首个 T4 归档以非活动状态导入，完整对照发现缺少 `approved_gpu_type_ids`、`environment_gpu_models`、`gpu_runtime_class`、`pilot_owner_ids`、`pilot_owner_only`、`template_enabled` 六项旧版参数，因此保留为未激活证据。重新用现网活动版本的同一源文件创建候选，仅将 `coder_access_host` 改为 `coder.lab.apple1ab.site`、将 `coder_ca_config_map` 置空。CPU/T4 候选分别比对 27/33 个真实输入和 5/6 个富参数，原业务配置一致。Policy 原模板 ID、CPU 和 GPU standard 资源池映射保持。两个验证通过的版本已激活。冻结的 T4 归档仍需用真实源文件回填后再复用。

## `r22a/blush-mollusk-13`

用户确认进度已保存后停止原构建。旧 Pod 退出，旧预留变为 RELEASED 后，从原 workspace ID 启动新 CPU 版本。Agent 在线，原 PVC UID、PV、Home 测试标记、2 vCPU／4 GiB 和 diagnostics 环境保持。新 Pod 解析使用公开域，无 `lab-coder-ca` 挂载。验证后已清除本次产生的测试文件。

`r22a` 通过新公开域和系统 TLS 真实登录，网页终端的 WebSocket 在新 Agent 中执行命令，返回 `/home/r22a`。VS Code Web 编辑器页面和 JupyterLab 返回 HTTP 200，官方 Coder CLI 经新域 SSH 实际执行 `pwd` 成功。桌面 VS Code 客户端实开与新 T4 实卡启动待验证。`r22b` 的已停止借卡工作区仍返回 `released`。

## 旧入口条件

重读工作区清单，另有 8 个已停止、4 个失败的工作区仍引用旧版本，全部设为 `automatic_updates=never`。现有工作区设置、旧回调、Caddy 路由、DNS、私有 CA 仍维持。两个 Longhorn NAS 备份目标可用。先确认其余旧工作区的下次启动策略与桌面连接，再安排网关只读预检及旧入口退役。

## 自动更新与退役前复测

- 用户确认后，按上一轮清单使用 `r22a`、`r22b` 各自身份经 Coder `autoupdates` 接口将 12 个指定工作区设为 `always`。逐个读回成功，原构建 ID 和停止／失败状态保持。Coder 的 `resolve-autostart` 对 12 个工作区均未报告参数不匹配。见 `next-update-results.json`。
- 新域重新验证公开 TLS、OIDC 登录、真实退出及回跳、再次登录、网页终端命令、VS Code Web 编辑器页面和 Coder SSH。独立 T4 测试使用新版模板和 `r22b` 基础额度，单卡 CUDA 实算成功，终端和 VS Code Web 返回 200。测试 Pod 退出、预留释放，随后仅删除本次新建的试验工作区，`r22b` 原 Home PVC UID 一致。见 `real-connections.json`、`legacy-gate-logout.json`、`real-ssh.json`、`t4-live-verification.json` 和 `t4-test-cleaned.json`。
- Keycloak 当前 client 与已复审输入一致，Coder 旧别名与私有 CA 挂载的移除补丁通过服务端 dry-run，完整 Deployment 差异仅为目标字段。运行中仍引用旧 CA 的对象为现有 Coder Pod。控制节点 179 别名与路由不存在，兼容 unit 已 inactive/disabled，当前查不到旧存储挂载。两个现行 NAS 备份目标可用。
- 旧入口维持当前，待获取真实 Caddy／DNS 的 sudo 只读预检与桌面 VS Code 实开结果。预检命令为 `sudo python3 /home/jay1an/coder/development/target/prepare-r42-window.t2AuS33L/preflight-legacy-host.py`，它只读取真实配置并验证候选，不修改服务。
