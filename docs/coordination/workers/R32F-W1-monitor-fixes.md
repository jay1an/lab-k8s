# 原 W1 R32F：连续 CPU 采样及监控展示收口

沿用原 W1 会话、工作树/分支，起点 bd64b05。读中央 `docs/reports/COORDINATOR-R32-REVIEW.md` 和 `scripts/review/r32-monitor-review.py`。只改原工具目录与报告，不替统筹合流，不自动联系其它 worker，不新开代理。

可与原 W3 同时开始。W3 先修真实模板安装/PATH，最后等待你的最终 monitor/status 文件清单与小提交。

## 已实际复现，定点修

1. `collect()` 重置 LAST 才取 previous，连续帧 CPU 永远 0。保留上一帧进程快照和真实单调时间再更新，覆盖受控短时真实 CPU 子进程的两帧增量；不只直接测 cpu_percent 算术。保 PID starttime 复用/退出/计数回退处理。文本单次也需真正采样，不能默认把所有进程算 0。
2. GPU mismatch 时 text/TUI 都不输出卡详情，尤其不能露出可能属于节点其它卡的 UUID/型号；unavailable 显示无法采集，只有确认为 none 才写未分配。保原 JSON 字段/已过采样合同，在新展示层过滤。TUI 必须显示分配卡的型号/UUID、已用/总显存、利用率和条形图；unknown/N/A 不假 0、不因 model=None 崩溃，不截断为只展示前两卡且无提示。
3. 未知 CPU/RAM 上限显示未知，只有明确 unlimited 才显示无上限，条形图不能把未知画成空闲 0。
4. 保旧 --watch/--period 机器输出兼容：显式 JSON 和 text 都能持续刷新并退出；非 TTY 默认仍 JSON，TTY 默认 TUI，保既有 --interval 参数意义清晰。不要只修 argparse，实际采至少两帧。

顺便完成本轮原需求中同一刷新循环的实际行为：暂停要冻结整帧（含进程/GPU）、c/m 和 --sort/--search 生效、q/Ctrl-C 可退出且恢复终端；处理小窗口/动态 resize、中文宽度和程序名控制字符，别在 shell 里输出任意转义序列。只需本轮几项定向 PTY/采样测试，不旧矩阵或新依赖。

## 验收与交付

中央脚本目前 W1 的 6 个目标失败，是新增反例；可在本树或显式 --w1 本树调用。若合理重构采样 API，保同等实际行为证据并明确告诉统筹如何接 QA，不改判据来绕失败。保 JSON `workspace_runtime_v1` 轻量且 metadata 不进 TUI、不上传进程参数；不读 environ。GPU 使用假卡覆盖，不伪称真实 GPU 通过。

本地提交产品和 `docs/reports/W1-R32F.md`，列 ref、实际测试/解释器版本、文件清单与未验边界。无 root/真实用户/Secret/库/集群/NAS/工作区操作，不下载、不 push。不要把宿主 PTY 结果说成默认镜像内实测。
