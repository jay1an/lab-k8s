# R73 工作区用量和网盘上传验收

2026-12-24，UTC+8。面向学生的操作见[使用指南](../STUDENT.md)。[上一版的 GPU 任务、选卡和双卡训练](COORDINATOR-R72-REVIEW.md)保持不变。

- [工作区用量](COORDINATOR-R73-TEMPLATES.md)已上线。网页终端运行 `workspace-status` 查看实时用量，Notebook 运行 `!workspace-status` 查看一次用量。三种官方环境通过真机验收，原有运行实例均未重启。
- [网盘上传](COORDINATOR-R73-EXCHANGE.md)已修复。在正式网盘使用专用验收账号，通过浏览器把 Python 脚本上传到“我的实验文件”，核对文件长度和下载字节。此前上传失败留下的学生文件未修改，未执行数据恢复。

## 现网核对

| 组件 | 已部署标识 |
| --- | --- |
| CPU 模板 | `aa0f6561-9ab4-4b77-833e-0ef3b5916d00` |
| T4 模板 | `0e453bc9-9a85-4fd5-9dc1-f17fc11fd76b` |
| 环境目录 | `workspace-images-10ccaacee2c5`，保留 R71 作为回退目标 |
| 网盘扩展提交 | 交换盘 `222dc4f2`，门户跳转 `1da2813e`，论文归档 `f3127a04` |
| 门户 | `portal-r72-4337c6882a6f` |
| Policy 与 Runtime 摘要前缀 | `bbe44986db04`、`f23019156fdd` |
| GPU 采集与读取摘要前缀 | `662c44047b12`、`b281d8642d1e` |

在 01 运行 [labctl](../../scripts/operations/labctl.py) 的 `doctor`，46 项通过。单独运行 `access`，12 项通过。模板激活后再次核对三种镜像和四个账号的可见范围、网盘适配器、训练权限、额度和数据卷，结果正常。检查从实验室内网发起，未改动远程接入、域名、VPN 或网关。

[运维入口](../../scripts/operations/README.md)列出各组件的独立验证命令。模板和网盘可以分别核对。不要为升级工具而强制停止学生工作区，也不要通过替换学生的同名文件来验证上传。
