# R50 · 简化备份与单账号工作区联调

2026-12-21 SGT。优先保证学生日常操作，暂停第十五轮独立加密副本开发，不启用第二套交换盘备份。没有改 Documents、论文、共享资源库、数据库或 etcd 备份。Documents 所在的 Cloud 联合日备仍保留 14 版全量加密包。

## 已验证

- Home 旧调度保留 7 个恢复点，每日 02:05。01 用户 cron 的 home_daily.py 同步，四卷各有 3 个有效日备点。没有主动删除原备份。
- 仅 r44qaabf396 原交换卷从 default 调至 nas-main，专属组 lab-exchange，仅 1 个成员。每天 02:35 运行 lab-exchange-daily，与 Home 同用 Longhorn，保留最近 7 点。在线块备份未另做应用层加密，NAS 是共同故障域。不能承诺正在写入的文件有应用级一致性。
- exchange_daily.py --trial 已执行，不用重跑。通过正式 OIDC 写入探针后、删除后分别触发同一 CronJob，新增上传 306806 和 72942 字节。临时挂载及 scope 清退。NAS 两点分别恢复到隔离新卷，以 UID 31101 只读验证 files 0700、第一版 65539 字节摘要、第二版文件不存在。临时卷、Pod、存储类清理。两项 --fresh 均通过。
- 恢复通过后，只对试点原卷调低 numberOfReplicas 至 1，实查两份仍 RW。确认绑定、备份、运行节点和两个 RW 后通过 Longhorn replicaRemove 收掉 01 计算节点上的多余副本。实际 lab-t4-02 单份 RW，healthy，DAV TLS 207/401/401/404。单盘故障需从 NAS 恢复。新卷初始化仍保留原双副本检查，未全员扩展。
- 线上 CPU 模板与 R42 活动记录一致。原助手无 exchange_ready 字段。go test ./cmd/lab-policy-helper 通过，linux amd64 独立助手已生成并固定摘要。使用 R42 CPU 包和已合流的 main.tf，仅试点 UUID 选择新版助手并启用受控挂载。terraform validate、官方 API 非活动版本导入、变量和五项用户参数检查通过。未切换公共版本，未启停用户工作区。

## 继续

在 01 的 development 运行 bash scripts/operations/exchange_helper.sh --trial。--check 已完成。SSH 连接 02 需要本人终端认证。只新增根所有、不可写、与原助手并列的 lab-policy-helper-r50，不替换原版。通过验收账号自己的 Coder API 启动原本停止的 r44-cpu-check，限定 1 CPU、2 GiB、无 GPU。只在此次验收挂载 Cloud，比较 /exchange 双向字节，清探针、卸载并停机。若出错先核对实际构建、Pod、挂载和 scope。保留原卷和私有记录。尚未验证真实工作区双向读写、正式自动撤权或常驻开放。
