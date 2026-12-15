# 平台数据库与 etcd 备份

控制节点 lab-control-01，主机时区 UTC，下列时间为新加坡时间。脚本依赖现有 kubectl 配置、NAS NFS4 挂载及离线 Kubernetes 镜像缓存。不会访问用户工作区文件。脚本运行前核对 NAS 来源。备份按控制节点新加坡时间命名，避免依赖 NAS 的文件时间。

## 部署与验证

在中央仓库根目录执行。PG 使用 jay1an 的 crontab，保留原有其他任务。首次安装从运行中的 postgres-0 生成自定义格式三库导出和全局角色，打包后使用 AES-256-GCM 加密，在 NAS 原子发布并读回。再次安装时重验现有备份。etcd 需要宿主机 root 读取本地 kubeadm 健康检查客户端证书。镜像缓存校验和及 etcd 3.6.8 的配置摘要均已固定。

```bash
python3 -IB scripts/operations/platform-backup/enable_pg.py
sudo /usr/bin/python3 -IB scripts/operations/platform-backup/enable_etcd.py
python3 -IB scripts/operations/platform-backup/check.py
```

第二条命令先实际执行一次 etcd 服务，成功后开启定时器并交互设置恢复口令。若最后口令环节未完成，保留现有本地密钥，重新执行第二条。至少 16 个字符，使用独立的高强度随机口令，保存在控制节点和 NAS 以外的密码管理器。不在命令行参数、日志和聊天中输入。两把密钥由口令经 scrypt 派生的密钥加密封装到 NAS 的 lab-keyset-*.enc。需核对安装器的 PASS encrypted recovery keyset readback。若本地 key 遗失，禁止直接重新初始化对应备份。

|任务|周期|保留|NAS 目录|
|---|---|---|---|
|PostgreSQL 三库与角色|02:17、08:17、14:17、20:17|7 天全部，30 个自然日内每天一份，12 个自然月内每月一份，使用同一批文件|/mnt/nas/platform-backup/lab-pg-v1|
|三库隔离恢复|每周日 02:47|仅保留结果，临时实例回收|同上，读取最新备份|
|etcd 快照与隔离恢复|每日 03:17|14 个自然日|/mnt/nas/platform-backup/lab-etcd-v1|

三库单独做逻辑导出，彼此不共享同一事务快照。单份上限 510 MiB，接近上限需改为流式加密。PG 任务依赖现有节点的 kubectl 身份和 postgres-0 名称。迁移后检查命名空间、Pod、镜像摘要、账号、定时任务及凭据有效性，避免两端同时生产备份。PG 备份执行环境与现网同版本，隔离恢复使用临时 Pod、拒绝进出网络、禁用服务账号令牌、内存盘、独立本地 Unix socket。恢复角色和全部数据库，遇到 SQL 错误立即退出，检查关键表计数。隔离实例不挂载现网数据库卷。etcd 每次从 NAS 解密后由 etcdutl 校验并恢复到私有临时目录，在单独网络命名空间中启动单成员实例，仅检查健康、版本与注册表前缀。两者均不回写线上数据。

## 日常检查和故障处理

```bash
python3 -IB scripts/operations/platform-backup/check.py
tail -10 ~/.local/share/lab-db-backup/{backup,verify}.log
systemctl status lab-etcd-backup.timer --no-pager
sudo journalctl -u lab-etcd-backup -n 20 --no-pager
```

PG 日志在首次定时运行后生成。检查任务未接入外部告警。检查器按最近 27 小时内同一服务运行 ID 核对最新 NAS 快照名、隔离启动和恢复成功日志。日志轮转或重启导致证据丢失时需重新执行验证。NAS 异常或缺失、密钥不匹配、最新文件解密失败时保留原备份，先调查再处理。若需停用，保留密钥和历史文件，仅移除 jay1an 用户 crontab 中以 lab-platform-backup-v1 标记的两行，执行 sudo systemctl disable --now lab-etcd-backup.timer。

## 灾备与迁移边界

两端本地 key 分别放在 ~/.local/share/lab-db-backup/key 和 /var/lib/lab-etcd-backup/key。仅在受信任的恢复主机上用 recovery.py 加密密钥包路径 全新私有目录 解出 pg.key 与 etcd.key。保留文件名和备份目录边界，AES-GCM 使用原文件名作为关联数据。先核对快照、角色和业务表，严禁直接向已有生产目录恢复。

迁移前冻结业务写入，重新执行 ~/.local/share/lab-db-backup/backup.py pg test（使用 /usr/bin/python3 -IB）和 sudo systemctl start lab-etcd-backup.service，并检查恢复结果。etcd 保持在 01。etcd 数据快照不含宿主机 PKI、NAS 文件、工作区卷和 Nextcloud 数据，不能单独代替整机灾备。隔离恢复并不等同于整个集群已完成灾难切换。上述任务只覆盖指定三库和 etcd。
