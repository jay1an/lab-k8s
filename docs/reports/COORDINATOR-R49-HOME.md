# R49 · 个人盘日备与方案 C 隔离实测

2026-12-18，新加坡时间。Longhorn 的 coder-home-daily 已启用，02:05 每日串行向 nas-main 写入，每卷保留该任务最近 14 份。包含未挂载卷。01 用户 cron 在 01:40 运行 ~/.local/share/lab-home-daily/home_daily.py --enable 校验并纳入新绑定个人卷，01:25、09:25、17:25 运行 --fresh。超过 30 小时无有效快照、策略漂移或绑定异常返回非零，写入本机日志（journalctl -t coder-home-daily）。没有外发通知。cron 用 UTC，脚本源为 scripts/operations/home_daily.py。更新脚本后需同步部署副本。新卷若错过纳入时间，需等下一轮或运维手动补跑。

首轮手动从相同 CronJob 创建 coder-home-first-r49，22:03:57 开始，用时 4 分 44 秒，Complete。4 份备份均 Completed，30 小时检查通过。首次自然调度预计 12 月 19 日 02:05，尚未观察。历史试验两卷未纳入。任务独立于门户备份记录，在线快照不能保证运行中应用事务一致性。NAS 为同站点备份。

| 个人盘 | 备份 ID | 恢复 dev UID | 普通文件数 | 字节 |
|---|---|---:|---:|---:|
| r22a | backup-8c0fe8684c184d73 | 31011 | 37 | 17268994 |
| r22b | backup-31fbe3bf1b124d5b | 31012 | 24 | 40043 |
| QA | backup-cf5d4323fa5c4b4b | 31101 | 7 | 3032 |
| 管理员 | backup-a7f7e0df3b514bf4 | 10000 | 0 | 0 |

临时 RWO 卷逐一校验来源 URL、容量及新卷标识，隔离命名空间只读挂载，按 dev 目录 UID 读取。首次探测误用根目录 UID 0，改用初始化目录。遍历排除 ext4 lost+found 后，权限拒绝为零。每个普通文件读取两次比对 SHA-256，不跟随链接，不输出内容和文件名。验证的是恢复副本可读性与重复读取一致性，未与在线原盘逐文件比对，未演练生产替换。临时卷、StorageClass、Pod 和 PVC 清理完毕。两个工作区仍 Running，重启数均为 0，两块闲置卷已恢复 detached。

## 运维复核

在 01 中央目录执行。第二条创建临时卷，先确认节点空余容量和隔离策略，当前四卷逻辑容量合计 202 GiB。

```sh
python3 -IB scripts/operations/home_daily.py --fresh
python3 -IB scripts/operations/home_restore_test.py
```

如需救援，先保留原卷和所选备份，另建独立 Retain 恢复卷，核对用户 UUID、卷来源和 UID，隔离只读核验后再决定按文件取回或停写切换。上面的测试会清理临时卷，不用于数据取回。停用日备时先停 01 纳管 cron，再移除本任务组标签并确认无活动任务，保留备份和所有生产卷。

## 方案 C 的现场阻断

两次运行 scripts/operations/exchange_probe.py。在 NAS 随机新空目录预绑定临时 PV，两个 T4 节点分别以 64001、64002 创建 0600 的合成文件。均映射为 99，双方均可打开对方测试文件读、写。复测正确退出 1。未测试其他账号目录，不能由此推断已经发生泄漏。已清理。现有 /nas 导出不可依赖 UID 隔离。禁止全局调整现有导出映射，避免影响网盘、公共库和备份。

下一步只做隔离候选。要求独立 NAS 导出保留不同普通身份、限制 root、无父路径旁路，禁止工作区直达 NAS 存储端口。若 NAS 无法满足，退到服务端受控导入导出。个人交换区需独立配额、备份和按人恢复证明。未挂载 /exchange，未移动 Documents 或 home。
