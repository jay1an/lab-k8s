# R19：只读采集入口审阅

W1 `b8d4256`，报告位于 `/home/jay1an/coder/worktrees/w1-platform-storage/docs/reports/W1-R19.md`。

只读采集入口接受。已审阅源码并检查 Python 语法与 `--help`；原样复制为中央 `scripts/review/ssd-maintenance-field-readonly.py`。本轮不再跑旧维护工具矩阵。

用户在 control、t4-01、t4-02 分别运行 `sudo python3 <collector> --timeout 120`，使用默认 `/data`，不传 `--output`，回传三段 JSON。命令读取数据量、占用者、挂载/fstab 和备份候选信息；sudo 用于完整观察目录用量及进程。超时/权限不足/工具缺失保留未知，退出 0 只说明挂载身份匹配，不表示配额或备份就绪。

`FIELD-STEPS.md` 仍为操作说明，示例备份中的远端 sudo 交互、两端身份与持久挂载变更须在拿到现场结果后定具体命令；目前不让用户执行该文档中的备份/停写/卸载/改盘步骤。

W1 本轮结束，其余 worker 暂停；下一步等三份只读结果，再准备一节点一窗口的实际维护范围。未执行 root、节点 SSH、数据写入、安装下载或部署；用户及系统盘、control Home 保留。
