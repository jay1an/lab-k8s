# 工作区资源监控

`workspace-status` 由[工作区模板](../coder-pilot/workspace/main.tf)安装到临时工具目录。终端中默认每两秒刷新，Notebook 里运行 `!workspace-status` 会显示一次文本。在普通管道里默认输出一份 JSON。脚本集成建议显式指定格式。

| 命令 | 用途 |
| --- | --- |
| `workspace-status` | 查看用量和进程。按 `q` 退出，空格暂停，`c` 或 `m` 按 CPU 或内存排序，`/` 搜索进程名，方向键滚动 |
| `workspace-status --format text --sort mem` | 显示一次用量和内存占用最高的 15 个进程 |
| `workspace-status --format json` | 输出 [workspace_runtime_v1](README.md) 元数据，不含进程表或终端控制字符 |
| `workspace-status --format text --watch --period 5` | 每五秒输出一份文本，用 Ctrl+C 停止 |

CPU 和内存来自当前容器的 cgroup。CPU 百分比以工作区的配额为分母。进程采样比较两次 `/proc/<pid>/stat`，按单调时钟计算间隔，用启动时间排除 PID 重用。程序列读取 `comm`，不显示命令行或环境变量。内存总量含文件缓存，进程列显示常驻内存。个人盘按 Home 所在文件系统统计，GPU 仅显示分配到当前工作区的设备。

## 维护与验证

- [监控入口](workspace-monitor.py)引用同目录的 [采集模块](workspace-status.py)。两份文件与模板的 `scripts/` 副本保持同步。拼写别名 `workspace-stauts` 指向同一个入口。
- Notebook 可能模拟终端。检查内核环境标识、输入输出设备、终端能力，隐藏光标失败时继续绘制。没有交互能力时使用一次性文本。
- 在仓库根目录运行 `python3 -IB -m unittest discover -s deploy/workspace-observability-r31` 和 `python3 -IBu scripts/review/r32h-agent-environment.py`。真机验证见[模板验收](../../docs/reports/COORDINATOR-R73-TEMPLATES.md)。
