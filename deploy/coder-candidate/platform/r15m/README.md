# R15M CPU控制更新操作器

仅统筹使用，先读 `docs/reports/COORDINATOR-R15M-LIVE.md`。已执行包在 `/home/jay1an/coder/development/target/prepare-control-r15m`，source9272516；后续版本新建目录，不覆盖该包或重复执行旧试验脚本。

脚本默认只读预检；`--execute --phase import`仅终端sudo导入两个明确镜像，`--execute --phase activate`由普通operator备份Policy、更新现有两个Deployment、退役已完成的一次性bootstrap env、等待正常退账并核对保留数据。不修改Home限额、NFS、网关、准入owner或开放资源池。

本次数据库只做加法迁移7→9，私有custom备份在包private，目录检查记录在evidence。回滚首先由统筹检查现状、保留新产生的账本和Home，必要时将两个Deployment恢复到private baseline中的旧镜像；不自动恢复旧数据库、不DROP新表、不清零账本、不恢复已退役bootstrap。Agent的DNS/连接缺口另外修订，不能借回滚关闭准入。

本次import/activate均已完成；CPU试验结束后池已暂停并有新审阅状态，因此旧bundle的严格preservation预检可能拒绝再次执行，这是预期保护，不按旧baseline覆盖现状。
