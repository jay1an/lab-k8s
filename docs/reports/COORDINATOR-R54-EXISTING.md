# R54 存量工作区升级

2026-12-21。通过 Coder 官方 API 全局复查，现有 14 个工作区全部为活动版本，outdated 为零。CPU 6 个（1 运行、5 停止），T4 8 个（全停止）。R44 已使用新模板。本次更新 r22a 的 2 个及 r22b 的 11 个工作区。

- 8 个原停机工作区保持停机，4 个上次启动失败的工作区通过新版 stop 构建转为停机。没有为它们申请显卡或进行启动验收，历史失败原因未复测。保留原设置，旧版 scratch_gib=0 在新模板中已取消。
- r22a 的 blush-mollusk-13 升级前仅检测到平台服务进程。短暂停止，确认资源释放后启动。已确认新 Pod、Agent 连接、原 Home PVC UID 和卷名、原 CPU/内存/节点与环境参数。通过 Coder PTY 核对个人 Python、pip 和 /exchange，运行 pip index versions boltons，包源读回 HTTP 200。未在学生环境试装额外包。
- 运维脚本位于 scripts/operations/r54。upgrade.py audit 复核学生工作区，update_running.py check 复核本次唯一运行实例。状态文件只留在 target/r54。
- R44 实测 GET /api/v2/lab/platform/workspace-images 为 HTTP 404。建议 R55 上线并核对已审核镜像目录和门户创建流程，按真实活动模板验收。GPU 重启调优按用户要求留到最后。
