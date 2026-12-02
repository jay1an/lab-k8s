# 原 W3 R32F：真实模板脚本安装与镜像 PATH

沿用原 W3 会话/工作树/分支，起点产品 39b6dd7、报告 c274b2b。读中央 `docs/reports/COORDINATOR-R32-REVIEW.md` 和 `scripts/review/r32-monitor-review.py`。只改原模板/脚本/必要测试及报告，不代改 W1，不新 worker/自动消息。

可与 W1 同时开始：先修下面两项；最终同步和端到端验证必须等 W1 R32F 真正成品，不沿用 bd64b05 旧 monitor。不需要等 W1 完成才开始模板修复。

## 两个已复现问题

1. **真实启动脚本失败，但退出 0。** Terraform 生成的 WORKSPACE_STATUS_WRAPPER 收尾带空格，shell 吞进其后 chmod/profile helper 等所有内容；实际文件无执行权限（本环境 0664）、未创建 profile。中央 QA 用 terraform console 渲染真实资源的 script 表达式，在自己的临时目录执行 /bin/sh，未碰用户文件。请修真实 heredoc，并新增这种实际渲染→完整安装→命令执行测试，不能只 grep 标记或手工另写一份 wrapper 来验。
2. **登录后镜像工具路径仍丢失。** 当前 helper 只补 CLI bin；按默认镜像已知 `/etc/profile` 的非 root PATH 重设后，`/opt/node/bin` 和 `/opt/jupyterlab/bin` 都不在 PATH。恢复平台实际需要的镜像工具路径并保用户自定义配置，不能仅因宿主 /etc/profile 不重设就宣称已过。使用合成 Home 实跑重设场景；明确解释器选择与 curses 支持，真实镜像验证可用离线缓存/自有测试环境，不进入当前 B Pod。不要改用户现有文件或以人工 export 当长期修复。

保共享 Home 幂等/并发、用户已有 profile 内容与自定义 PATH；不重置原配置。profile 不可写的行为说明清楚，不把警告当永久修复成功。

## 联调和交付

等原 W1 R32F 小提交/文件清单后同步全部成品（canonical/tool copy 一致），实际生成脚本安装到自有临时路径，然后 login、非 login/IDE、PTY 默认交互、q/Ctrl-C 恢复、多行 text、非 TTY JSON、--watch 持续和 Agent 显式 JSON。当前 worker 原测试可保留，但不能代替完整安装测试。无需全 Terraform 旧矩阵/SHA。

本地提交与 `docs/reports/W3-R32F.md` 列 ref、消费的 W1 ref、实际执行链和未验镜像/GPU边界。新模板需用户择时更新后生效，不能称当前终端已修。无 root/真实账号/Secret/库/集群/NAS/工作区操作，不导入/下载/发布/push。

W2/W4 无活；本轮合流通过后才由统筹给原 W5 短验，不现在重复验旧交付。
