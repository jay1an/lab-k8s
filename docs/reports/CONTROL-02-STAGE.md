# 应用迁移第一阶段 · 2026-12-15

[备份与恢复](CONTROL-02-BACKUP.md) 已完成真实三库、etcd 和三库跨机恢复演练。01 仍是生产唯一写入端。02 保持 cordon 及预留污点，后续仅允许定向验证与指定应用。未迁移 etcd，未切 DNS、Tailscale、网关或网盘。

## 离线预置

中央完成源端脚本预检。01 现网 PostgreSQL 18.6 镜像已在 02 缓存。两台主机上容器镜像仓库均要求管理员权限，02 还需要操作者交互登录。使用以下命令复制 Coder、Keycloak、Policy、Resources 和当前线上门户五个固定摘要镜像及 629 MiB 只读运行时文件。使用现网版本，避免同时改变功能。运行时目标为 02 的 /var/lib/lab-platform-02/runtime-pack，源保留在 01 的 /data/lab-candidate-r8/runtime-pack。已存在的目标目录只核验，不覆盖。临时 SSH 连接会在命令结束后关闭。

```bash
cd /home/jay1an/coder/development
python3 -IB scripts/operations/control02/stage.py --apply
```

## 隔离验证与切换边界

中央已在 01 的临时副本核对 /healthz、/lab/ 和页面引用的 JS，SHA-256 为 7778b579121c9f0d7fcddb37d4b95cdf75b958ec7bf27340b291ede41041b27d。验证副本不匹配生产 Service，使用回环端口转发，已清理。预置结束后在 02 运行下列命令，比较两个结果。

```bash
python3 -IB scripts/operations/control02/portal_probe.py lab-control-02
```

后续先确认 02 数据盘与持久目录、容器 UID、独立 PV 和回退点。原库仍有在线连接，正式迁移须冻结相关写入后再次备份并验证，保证同一时间只有一端写入。未切换前旧服务继续运行；新端已接收写入后严禁直接回指旧库，需先对齐增量。下一步单独核验网络策略与网关来源地址，保留当前域名、账号和个人盘。Nextcloud 使用单独数据库及 NAS 文件，另行安排一致性备份与恢复验证。
