# 已退役的单次操作

以下文件从 `scripts/operations/` 转入，子目录与原路径相同，统一加 `.txt`。旧提交保留原始路径，相关历史报告中的命令只供追溯。请使用[当前运维入口](../../../../scripts/operations/README.md)。

| 历史范围 | 保留的原文件 | 退役原因 |
| --- | --- | --- |
| 主机更换与网络恢复 | `hardware-shutdown-20261125.sh`、`network-repair-20261125/` 下三个脚本 | 绑定当时的网卡、地址、签发请求和关机顺序 |
| 网盘接入 | `nextcloud-cert-stage.sh`、`nextcloud-link-check.sh`、`control02/cloud_prepare.sh` | 适用于迁移前 01 的 Docker 容器或 02 的初始准备 |
| 实验盘单人试点 | `exchange_runtime14.sh`、`exchange_runtime18.sh`、`exchange_helper.sh` | 绑定早期试点程序、账户与运行环境 |

[早期发布说明](backend-r139-r270.md)保留 R139 至 R270 之间的升级和回退条件。仍由发布和恢复程序引用的代码保留在原位。
