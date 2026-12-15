# 02 应用迁移验收 · 2026-12-15 新加坡时间

后续入口变更见 [02 正式 Web 网关与路由交接](CONTROL-02-EDGE.md)。以下入口状态以应用迁移当时为准。

**02 是三库和 Nextcloud 的唯一生产写入端。** 已完成本轮切换。01 的旧数据卷保留，禁止直接启用旧库或回滚到引用旧卷的 StatefulSet。发生故障先停止写入并保护 02 当前数据，再从最新一致副本恢复、核对增量和业务计数，确认单写后恢复客户端。

## 当前部署

- 02 承载 PostgreSQL、Keycloak、Coder、Policy、Resources、门户和 Nextcloud。保留 cordon 和预留污点，通过指定节点和容忍度运行。部署更新必须保留这些调度设置和新 PVC。保持原应用版本。
- 02 本地 Retain 卷为 candidate-pg-data-02、candidate-pg-backups-02 和 lab-platform-runtime-02。数据库位于 /var/lib/lab-platform-02/postgres，运行包位于 /var/lib/lab-platform-02/runtime-pack，备份暂存目录位于 /data/lab-platform-02/postgres-backups。数据库仍是单实例。
- 01 保留 Kubernetes 控制面和 etcd、Runtime、备份调度、Caddy、DNS、Tailscale、网盘发布和归档任务。现有域名、入口地址 .205、个人盘和计算节点不变。01 到 02 的网关流量经 Calico 隧道，按 172.20.242.0/32 分别放行门户、Policy、IdP 和 Coder 的服务端口。

## 现场证据

[迁移前恢复验证](CONTROL-02-BACKUP.md) 通过。scripts/operations/control02 下的 stage.py 预置五个固定摘要镜像及运行包，补齐 containerd 规范名。portal_probe.py 校验隔离副本，move.py 滚动迁移门户与 Resources。volumes.py 准备独立卷。cutover.py 完成停写、无客户端核对和停库冷复制。这些为本次操作记录，不能在现网重复切换。

- 停写后加密快照 20261215T132444558541.aes。冷复制核对 3286 个文件摘要、页校验、数据库系统标识和 11 项业务计数。
- Coder 启动期间重启两次，上次退出日志有 OIDC 502。恢复后六个 Pod 全部就绪，两工作区 Pod 未重启，两个代理均有近两分钟心跳。脚本现已调整为等待 IdP 和 Policy 就绪后再启动 Coder，未为验证此调整再次停服。
- 02 上 links.py 检查 DNS、TLS、IdP discovery 和 Coder health 均通过。门户 JS 摘要仍为 7778b579121c9f0d7fcddb37d4b95cdf75b958ec7bf27340b291ede41041b27d。r22b 通过 Keycloak 登录 Coder，用户与平台 me 均返回 200。Nextcloud 五个身份的登录、双库 DAV 权限、上传入口和旧上传区退役复测通过。未从独立校外设备复测。
- 切换后 15:01:57 三库新备份 20261215T150157163408.aes 已在 NAS 验证并分别在 01、02 隔离恢复，调度和时效检查通过。etcd 仍由 01 备份。临时 SSH 控制连接已失效。

## 网盘已切换，入口仍在 01

以下各阶段按时间记录。切换命令已经执行，禁止重跑。最新状态及后续工作见文末。

## 网盘检查与在线演练准备

01 现场清单显示 ra-db 为 PostgreSQL 16.16，数据库 29,703,191 字节。ra-app 的 /var/www/html、数据库、Redis 为本机卷。/archive-store 可写，/archive-ro、/datasets、/models 只读，均挂载 NAS。五个定时任务最近结果成功。网关有 7 个集群上游及 192.168.1.205:8080，后续需区分仍使用的路由和旧服务。未改路由。

在 01 运行以下命令，需本机 sudo。已执行并通过，结果见下。

```bash
cd /home/jay1an/coder/development
sudo /usr/bin/python3 -IB scripts/operations/control02/cloud_rehearsal.py
```

本次为在线演练。取 ra-db 同镜像，在无网络、不挂生产卷的临时容器恢复单库，核对表数、用户、存储、挂载、文件缓存计数。在线变动可能引起计数不同。应用卷与部分部署文件仅做加密回读和 tar 目录校验，未启动第二个 Nextcloud。NAS 用户文件及论文只统计用量，未复制。未覆盖 Redis、镜像导出和主机全部配置。正式切换仍需一致性备份与停写核验。

加密目录为 /mnt/nas/platform-backup/lab-cloud-rehearsal-v1/时间戳。使用已纳入恢复密钥包的 etcd 备份主密钥，通过 cloud_rehearsal.py 的 derive 与目录时间戳派生独立密钥。须先验证 manifest.aes，再按文件名作为 AES-GCM 关联数据解密 db.aes 和 app 分块，核对清单哈希。应用树在 _data/ 下。缺清单的目录为未完成演练，不能据此切换。该脚本单次执行，无自动清理历史备份。

## 网盘数据库与文件分批演练通过

20261215T151238860344 已通过隔离恢复。表、本地用户、存储、挂载、文件缓存计数依次为 145、5、16、31、560，临时数据库已清理。应用包 285123584 字节回读成功。用户数据约 477 MiB，归档约 3 MiB。旧脚本静态引用 pg_dump、rsync、tar 等，未据此推定其备份可恢复。

在 01 以 jay1an 运行以下命令。脚本通过 SSH 对 02 做主机身份、容器运行时、NAS、端口及现有入口检查，再由本机 sudo 执行 cloud_files.py。SSH 检查失败时仍可独立演练文件恢复。

```bash
cd /home/jay1an/coder/development
bash scripts/operations/control02/cloud_prepare.sh
```

单次文件备份位于 /mnt/nas/platform-backup/lab-cloud-files-v1/时间戳，密钥由 cloud_rehearsal.derive 使用同一恢复主密钥及 files- 加目录时间戳派生。先验证 manifest.aes，再按 files 分块编号解密并核对总长度、SHA-256。仅处理 research-archive 下 nextcloud-data、archive、inbox、review、manifests，不递归备份历史 backups，不复制公共库。限制 tar 大小 1536 MiB。临时恢复只验证普通文件内容并与源比对，未复建 ACL 或验证目标机写权限。备份与源在同一 NAS，无法抵御整机损坏。待正式停写时须同步核对数据库、文件、应用、上传队列和发布状态。不得直接将两次在线演练作为同一时点恢复集。

## 网盘文件及 02 主机准备

文件批次 20261215T151611822500 完成加密回读、临时恢复与生产源比对，共 565 个文件，503648779 字节。发布中转目录为空，发布状态目录存在。02 使用 containerd.io 2.3.6，未装 Docker、Tailscale、NFS 用户态助手，未挂载 NAS。宿主机三个域名解析失败，先前 Pod 检查通过。01 的 DNS 对三个主机名均回答 .205。

首次在 01 以 jay1an 执行下列命令，导入完成后校验中止。续验命令见末尾。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_node.py
```

核对源容器和标签，镜像包经临时 SSH 连接复制，校验 SHA-256 后仅导入 lab-cloud-stage 命名空间，核对四个镜像配置摘要。保持 k8s.io 命名空间和现网工作负载不变。02 先用指定网关地址验证 TLS，再为无法解析的名字补 /etc/hosts，原件备份在 /var/backups/lab-cloud-02-hosts-*。若普通 HTTPS 复测失败则还原。成功后临时条目会保留至网关迁移，届时仅移除 lab-cloud-02-stage 标记行并复测，避免覆盖后来修改。若后续 NAS 测试失败，已验证的映射与镜像保留供重试。

在私有挂载命名空间使用内核 NFSv4.2 对 research-archive、datasets 和 models 分别做只读探测，核对 UID 99，结束后卸载。不挂载 NAS 根目录，不写 fstab，不安装软件。临时探测参数不用于生产。尚需准备正式挂载、写权限和应用隔离演练。网关仍在 01，未变更 DNS 服务、Tailscale 或路由。

## 02 镜像续验

首次传输包摘要验证、临时命名空间导入成功，第一次对比时报 image mismatch。原脚本直接比较 Docker .Id 和 containerd 的 config.digest，缺少两端摘要，无法判定源 ID 对应层级或确认镜像相同。此次未执行 hosts 或 NAS 步骤。02 六个核心服务 Running，01 网盘状态返回 200。

在 01 运行以下命令。仍需本机 sudo、02 SSH 和目标机 sudo。01 本地临时导出，直接复用 02 暂存，不重传。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_node.py --reuse
```

通过导出前后的容器与标签身份校验，从 manifest.json 取得 linux/amd64 配置原文并计算摘要。02 按内容地址核验索引、清单和配置，校验配置匹配及层存在性。通过后才检查网关和 NAS。14 项本地测试通过，尚未现场续验。

## 02 预置通过，待跨机隔离演练

--reuse 确认四个源镜像 ID 均等于目标根摘要。Nextcloud 的根为单架构清单，另三个根为索引。四个 linux/amd64 配置摘要逐项一致。02 上的临时 hosts 映射将三个域名指向 .205，原件在 /var/backups/lab-cloud-02-hosts-8b78d7cba254aecf。固定地址和普通 HTTPS 均为 200。NFS 助手未安装，内核临时只读检查 research-archive、datasets、models 均通过，无常驻挂载。未切换入口。

在 01 以 jay1an 执行下列命令。需要本机 sudo 和临时 SSH 登录，02 非交互 sudo 预检失败会在发送备份前停止。脚本不修改 sudo 配置。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_trial.py
```

只使用前述两个已验证的在线批次。01 验证和解密后通过 SSH 管道传输，恢复主密钥留在 01。02 在私有 tmpfs 临时目录校验内容，使用 lab-cloud-stage 下的 PG16 和 Nextcloud 镜像。仅通过私有 Unix 套接字连接临时库，使用临时配置关闭 Redis 缓存和文件锁。核对五项数据库计数、565 个文件、版本、维护与升级状态、OIDC、外部存储、共享文件夹插件和账号列表。正常结束应同时看到 PG16、Nextcloud、临时目录清理三项 PASS。镜像缓存可保留。

本地 18 项测试与现网预检通过，02 真实恢复结果待回传。CLI 演练不覆盖 Web、Redis、OIDC 回调、正式挂载或上传归档任务。最终切换前须按同一停写点同步最新数据。

## 首次跨机恢复中止与修订

现场两镜像准备、三个传输摘要及结束标记校验通过。旧版 cloud_trial_target.py 第 140、58 行表明解包应用卷时遇到非普通条目或大小限制。旧错误未包含具体类型，原因仍待现场计数确认。用户文件尚未解包，临时数据库尚未启动。现网状态接口复核为 HTTP 200。

应用卷先释放普通文件，再在虚拟目录树内解析链接，仅重建指向 _data 内现有文件或目录的链接。拒绝链接越界、写入路径重叠、循环、特殊文件。用户数据包仍只允许目录和普通文件。调整所有权时不跟随链接。应用包容量上限为 3000 MiB 且保留 2048 MiB 临时空间，输出分类计数和容量诊断。26 项本地测试与预检通过，实际恢复待在 01 重跑上方 cloud_trial.py 命令。沿用原加密批次和镜像。

## 第二次跨机演练与 PG16 修正

02 应用包解出 29197 个普通文件（785 MiB）、113 个软链接，硬链接为零。565 个数据文件计数及应用标志检查已通过，临时 PG16 进程提前退出。旧诊断只包含 not found 和 pg_restore，无法单凭关键词判断命令是否缺失。

01 上 PostgreSQL 16.15 实测即使设置 PGDATABASE，原 pg_restore 命令仍报缺少 -d 或 -f。已显式加入 -w -d postgres，保留私有套接字与禁用 TCP 设置，新增命令可用性、输入可读性及执行阶段诊断。本地使用两套临时 PG16 数据目录及合成表，实测导出、执行修订后的恢复脚本、校验五个计数和停止实例。27 项测试通过。现网状态 HTTP 200。尚未在 02 用实际批次复测，01 保持生产服务。

在 01 重跑 `/usr/bin/python3 -IB scripts/operations/control02/cloud_trial.py`，继续使用相同的两批加密备份。

## 02 命令行恢复通过，下一步验证 Web

现场 PG16 隔离恢复及五项计数均通过。Nextcloud 34.0.6 的 status、app:list 和 user:list 成功，关键应用已启用，列出 10 个账号，文件树还原 565 个文件。临时目录已清理。生产网盘仍在 01。

在 01 以 jay1an 运行以下命令。沿用原来的两个加密批次和四个暂存镜像。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_trial.py --web
```

命令行恢复通过后，仅在 02 临时进程的私有网络命名空间启动回环 Redis、Apache 和 Nginx，启用副本 Redis 缓存与文件锁。检查状态文档、直接登录表单页、匿名账号查询拒绝、Redis 数据命令增量及临时服务退出。使用演练专用代理配置。此步骤不向真实 IdP 提交账号，不开放端口给局域网，不挂载生产 NAS，不测试真实上传与归档。

本地 30 项测试通过。01 上额外用临时解包的 Nginx、Apache、Redis 及回环动态端口测试静态页转发和 Redis 命令计数，进程已退出，测试目录已移除。02 容器内的网页和缓存联调尚待现场验证。仍需后续生产路径、登录、上传和停写窗口验收。

## 02 Web 演练通过，待登录与存储验收

02 私有网络中的 Nginx、Apache、Redis 联调通过。状态页和直接登录页均为 HTTP 200，匿名账号请求 401。Web 测试期间观测到 46 次 Redis 数据命令。临时树已清理，网关和生产网盘仍在 01。

01 上使用 r22b 验证了此次验收用的登录流程。Keycloak 回调 HTTP 303，账号接口 200，两个 DAV 路径均为 207 且无写权限，上传页均为 200 且允许提交。35 项本地测试通过。以下命令仍需 01 终端发起。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_trial.py --accept
```

新选项复用两批隔离数据。在 02 临时挂载 research-archive，用 UID 99 对 nextcloud-data 和 archive 检查访问权限，并仅在 research-archive 顶层创建随机命名的 128 字节探针，写入、同步、回读、删除并卸载。该可写挂载不提供给应用。两个公共库临时只读挂载，在副本内验证 DAV 和上传入口。没有提交或发布文件。

仅 --accept 模式在独立网络内增加至 01 网关 .205:443 的临时连接，IdP 域名映射只给副本，TLS 仍由应用验证。01 校验客户端、回调地址、PKCE 和 state，直接对 Keycloak 使用 r22b，授权回调和预期用户标识经 SSH 回传给副本，账号密码留在 01。无新增外部监听或长期路由。验收后清理临时网络、挂载和副本。正式挂载、发布和归档任务的迁移、停写同步与正式切换仍待完成。

## 02 登录及 NAS 验收通过

--accept 现场 UID 99 访问检查、NAS 临时文件写入回读删除与卸载通过。02 恢复副本上，r22b 经真实 Keycloak 登录并核对身份，回调 303、账号与 CSRF 接口 200、两个只读 DAV 目录 207、两个上传入口 200。匿名请求 401，Redis 数据命令 46 次，临时树已清理。未向公共库发布文件，未测试正式路由和真实工作区读取。当前生产仍在 01。

### 运行环境预置

计划用 02 现有 Kubernetes 管理网盘进程，避免在同机再引入 Docker 网络服务。01 的发布器通过 os.link 从 NAS 暂存目录原子发布，跨挂载点可能失败。保留 01 现有发布工作目录、队列状态和同一挂载内的发布机制。现有五个定时任务保持原样。切换前需将涉及本地 Docker、occ、数据库备份和扫描的步骤逐项对接新服务。不得同时启用两个发布器或归档器。

在 01 使用以下命令。01 只读获取服务依赖、任务脚本关键字和定时任务结果，不打印配置值。02 在本地转存已验过的四个 linux/amd64 清单到 k8s.io，使用独立镜像名，校验清单摘要。在 /var/lib/lab-platform-02/cloud-nas 下建立 datasets、models、research-archive 三个只读 NFSv4.2 挂载，父目录限 root。挂载单元写入 /etc/systemd/system，成功后保持活动，暂不设置开机启动。临时无卷 Pod 仅执行版本命令，结束即删除。不启动生产网盘或更改网关。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_prepare_runtime.py --apply
```

39 项本地测试、三个 mount 单元的 systemd-analyze verify、集群 Pod 服务端预检和备份时效检查通过。尚未现场执行 --apply。正式切换仍需单写控制、最新一致性备份、数据同步、定时任务对接与实际上传验证。

## 01 运行依赖清单

现场清单通过。/archive-ro 对应 research-archive/archive。五个定时器上次结果均为 success。另有 /etc/cron.d/research-archive 每五分钟通过 docker exec 以 www-data 身份在 ra-app 调用 cron.php。切换停写和恢复时都要覆盖该任务，保证只有一个调度端。以下按静态引用记录，仍需在目标环境实测。

| 任务 | 迁移依赖 |
| --- | --- |
| lab-library-r45 | 保留 01 同挂载点发布，调整 Docker 挂载检查及 occ 访问 |
| archive-watch | groupfolders:scan 和 files:scan 改为新应用 |
| backup | 替换 ra-db 的 pg_dump、docker cp 和 Compose 配置备份，保留 NAS 备份 |
| verify-archive | 未发现 Docker 关键字，复核归档路径 |
| security-report | 切换数据库、反向代理日志、occ 与配置查询 |
| cron.php | 从旧容器调用切换到新应用，防止重复运行 |

清单完成只表示第一阶段结束。随后是 SSH 登录 02 预置镜像和挂载，最后实际创建短时 Pod 检查四个镜像。server dry run 不会产生 Pod。

## Kubernetes 预置和集群链路验证通过

现场 cloud-image-check-9cea77b6 的四个版本命令均退出 0。已复查节点缓存及事件。02 上三个只读 NFS 挂载已活动，尚未启用开机挂载。新建 lab-cloud 命名空间，强制 restricted，网络默认拒绝。四对固定到 02 的 Retain PV/PVC 已绑定，仅映射 datasets、models、research-archive/nextcloud-data 和 research-archive/archive。1Gi 是用于静态绑定的容量字段，未对 NAS 设置配额。

cloud_cluster.py 以 UID 99 核对四个容器挂载来源、NFSv4 和只读权限均通过。PHP 访问 IdP 发现端点得到 200 且 issuer 一致，01 请求 02 临时 ClusterIP 通过。cloud_kube_trial.py 使用测试数据在 02 运行 Nginx、Apache、Redis 和 PG16，PHP 通过 Unix 套接字实际查询数据库并读回缓存值。首次测试脚本的 http 命名冲突已修复，含文件流传输的复测通过。临时 Pod 与 Service 均已清理，保留卷和网络策略。42 项本地测试通过。

### 下一步

在 01 操作终端执行以下命令。先经 SSH 连接 02，再由 01 sudo 解密原有两个验收批次。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_kube_trial.py --prepare
```

02 在 /var/lib/lab-platform-02/cloud-state 下预备空白 app 和 db 目录，仅接受对应 UID 99、70 和私有权限。固定本地 Retain 卷的 10Gi、20Gi 为绑定声明值。各卷只做一次临时文件写入、读回和删除。拒绝复用非空目录。真实演练使用 01 私有 tmpfs 目录与 02 独立内存卷，生产数据目录不挂入恢复 Pod。公共库保持只读。使用本机端口转发复核 r22b OIDC 和 DAV 权限，结束清理临时资源。尚未现场执行。无需重新导入镜像，暂不切换网关、发布、归档、备份和 cron。正式迁移仍需单独完成一致性停写与任务适配。

## 持久卷及真实备份验收

现场 --prepare 通过，两个本地卷通过 UID 99 和 UID 70 写入检查。Kubernetes 临时卷恢复 PG16、29197 个应用文件及 113 个链接和 565 个数据文件。数据库五项计数、r22b 回调与账号、双库 207 只读权限及两个上传页面均通过。临时 Pod 已删除。生产数据库和网盘写入仍在 01，持久卷尚未导入生产数据。

已预留 lab-cloud/cloud 集群内部服务 172.21.145.177:8080，当前无端点。StatefulSet 模板以零副本通过 API 服务端预检，尚未部署。cloud-jobs 命名空间角色与绑定已建立，仅允许访问 cloud-0 的 Pod、日志及 exec。通过 impersonation 实测可读取指定 Pod、发起 exec，不能读 Secret 或创建 Pod。没有创建持久令牌。

02 实际容器测试用合成数据验证私有套接字连接、cloud_owner 非管理员、应用无法使用 postgres 身份，0、5 MiB、32 MiB 请求经 Nginx 送到 PHP 后哈希一致。代理候选体积限制 64 MiB，正式发布前再对照现网限制。首次合成测试的数据库重复启动已修复，复测通过。临时 Pod 已清理。47 项本地测试通过。

### 01 离线交接校验

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_handoff.py
```

以 jay1an 运行。需要 01 sudo。只在临时目录校验 Caddy 上游配置和发布、归档扫描、cron 候选脚本，输出备份与安全报告的白名单结构以及当前上传设置。保留旧任务和网关。随后在隔离内存卷中使用 cloud_owner 恢复先前的演练批次，检查 OIDC 和双库上传 API，包括分片合并和摘要。只走临时 Pod 的端口转发，不发布至真实公共库。首次现场运行通过，datasets 5242893 字节和 models 4097 字节均完成摘要校验。

尚需对齐备份和安全报告，处理网盘上游的上传限制，准备 02 正式挂载及开机依赖；停写时冻结五个定时器与 cron，排空请求、生成同一时点的数据库和文件备份。旧服务完全停写后才能启用新写入端。新端接受用户写入后禁止直接回指旧库。

### 公共库大文件

02 候选 Nginx 与 Apache 不设请求体大小上限，PHP 表单参数保持 01 的 20G。02 隔离代理和 PHP 已通过 0、5、32、65 MiB 请求摘要检查，临时 Pod 已清理。独立的 lab_library 插件在初始化时默认限制整份文件 10 GiB。当前实现将 0 当作零字节，因此使用 PHP 64 位整数上界。保留 5 MiB 分片、原有权限、同名拒绝和校验。合并时分片和成品会同时占用 NAS，需预留约两份文件空间，长时间合并仍可能遇到超时。

在 01 以 jay1an 执行以下命令。先在临时还原库中应用配置，用 r22b 对两库分别声明超过 1 TiB 并只传最后 13 字节，再完成小文件分片和摘要检查。通过后才修改 01 的插件配置并回读，失败尝试恢复原值。此设置随正式数据库迁移，旧快照不含该设置。尚未验证实际 TiB 级文件的全程上传、合并与发布。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_uploads.py --apply
```

### Nextcloud 正式切换准备

01 已确认 datasets 和 models 的 max_file_size 配置回读通过，保留 5 MiB 分片。02 的临时 Pod 用独立内存卷测试正式导入函数，54 张模拟表恢复后计数 54、1、2、3、4，数据库正常关闭，Pod 已删除。首次模拟的源库与目标同卷触发非空保护，现将模拟源库放在独立临时目录。网关仍指向 01。以下为首次执行记录，失败后请使用末尾的重试命令。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_cutover.py --apply
```

由 jay1an 在 01 的交互终端执行。02 SSH 和 01 sudo 按提示输入。会启用 02 四个 NAS 开机挂载，仅 nextcloud-data 允许应用写入。停写前以只读方式校验挂载，确认目标卷空闲、上传队列无在途任务。若控制节点重启后 NAS 未就绪，应用启动检查会拒绝本地目录，先核实挂载再重建网盘 Pod。

脚本保存原任务、网关路径和新任务运行文件到输出中的 /var/lib/lab-cloud-switch-* 目录，切换后不要清除此目录。暂停五个定时器和 cron，等待运行任务结束，禁用四个旧容器自启并排空请求。停写备份回读后导入 02，核对五项计数、r22b 登录、只读 DAV、上传配置、后台任务权限。切换 Caddy 会短暂重启网关。随后恢复任务，运行发布和备份服务并从 01 验证五个账号。原有 Docker 卷和 NAS 资料保留。实际切换后需以运行结果为准。

出现故障时先看 routing 标记、网关当前链接、cloud-0 和四个旧容器的状态。网关尝试切换前的常规异常会尝试回退，02 曾启动时须先确认缩容到零且 Pod 消失。若出现 routing 标记或写入端不确定，保持旧容器停止，核查网关和 02 并向前修复。断电、强制结束或集群失联时不能保证自动恢复。非空卷不自动清理或覆盖。不要直接重跑旧 Compose。

加密备份写入 /mnt/nas/platform-backup/lab-cloud-live-v1 下独立批次。使用 cloud_daily.derive 和已托管的 etcd 备份主密钥，先认证 manifest.aes 和 db.aes，再用 cloud_rehearsal.recover 依 manifest 中的 app 和 files 信息恢复两份 gzip tar 到空白隔离目录。停写包应用目录为 _data，日常包为应用根相对路径。PG16 先在隔离库以 cloud_owner 恢复，确认账号、文件与权限后再考虑恢复生产。日常备份是在线快照，保留最近 14 个完整日常批次，停写批次和旧备份独立保留。公共 datasets 和 models 实体不在网盘备份内。安全报告按保留的 Web 日志汇总状态码，最多取近七天十万条记录，不记录请求路径及查询参数。

### 2026-12-15 首次正式切换回退

批次 20261215T223355033906 在网关变更前回退。01 网盘状态正常，五个任务定时器活动，五身份 OIDC、DAV 与上传入口权限复测通过。02 的 cloud StatefulSet 为零副本。用只读失败卷和内存 PG16 重现 pg_restore 意外 EOF。locale 提示来自 initdb。02 的 input 仅 360448 字节，01 NAS 上 db.aes 为 4097163 字节，去除加密开销后应为 4097135 字节。尚未解密核对该批次。未判定传输中断的底层原因。

新流程在发送端等待接收回执，接收端按长度读取、校验 SHA-256 后改名，再通过独立命令回读摘要。日常导出先在数据库端检查目录再校验跨机摘要。02 隔离验证用 7123228 字节模拟库覆盖导出和导入，54 张表和四个业务计数匹配，临时 Pod 已清理。55 项自动化测试通过。

仅适用于此次回退。由 jay1an 在 01 执行。

```bash
cd /home/jay1an/coder/development
/usr/bin/python3 -IB scripts/operations/control02/cloud_cutover.py --apply --retry
```

先核对生产源、02 零副本对象 UID、版本和规格，确认失败目录标记后将其改名为 cloud-state-failed-20261215T223355033906 保留。01 继续在线时，解密认证该次 db.aes 并在 02 临时内存库导入。成功后才进入停写，正式迁移重新备份当时数据。不得将旧批次作为生产库重新上线。若 02 规格或写入状态变化，停止重试并查当前状态。

## 正式切换与迁移后复验

2026-12-15 23:22 新加坡时间，切换完成。停写备份 20261215T232133765683，首个在线批次 20261215T232249312981。01 的 /var/lib/lab-cloud-switch-b0y9hnx8 含任务运行文件，必须保留。已确认 complete 标志及 routing 指向当前 Caddy 版本。01 原 Nextcloud 四个 Docker 容器全部停止，restart 为 no。旧卷和 02 首次失败的离线副本保留。当前写入只在 02，严禁重启旧 Compose。

- 02 的 lab-cloud/cloud-0 四容器均就绪，28 分钟零重启，Service 后端唯一。Nextcloud 34.0.6，非维护状态，无待升级。NAS 仅 nextcloud-data 可写，archive、datasets、models 均只读。网关仍在 01，经 172.21.145.177:8080 转发。
- 五个身份验证通过，教师对两库 404 符合既定权限。01 发布、归档扫描、备份、安全报告及完整性检查在切换后均 success。cron 已指向 cloud-0，实测 lastcron 在五分钟内。旧监控脚本仅替换三个 occ 调用，其余内容逐字比对一致。
- 已实跑 sudo /usr/bin/python3 -IB scripts/operations/control02/cloud_live_verify.py 20261215T232249312981。验证日备份存档根为应用目录本身的恢复路径。认证解密 4125871 字节数据库、29198 个应用文件、113 个软链接和 565 个 NAS 文件，PG16 计数 145/5/16/31/560。隔离副本通过 r22b 回调、双库只读及上传页、超过 1 TiB 的声明与末片、普通文件整份摘要。未实际传输 TiB 文件，未向生产库发布样本。临时 Pod 已清理。在线备份可能在并发写入时产生差异，恢复演练按清单严格核对。

## 入口准备

02 的 systemd-resolved 曾选择 223.5.5.5 导致通配工作区域名失败。已执行 edge_dns_target.py，/etc/systemd/resolved.conf.d/60-lab-portal.conf 将 ~lab.apple1ab.site 交给 192.168.1.205，恢复迁移前 hosts。独立随机子域名、三个主机名、HTTPS 及普通 DNS 均通过，kubelet 和 containerd PID 不变。

edge_trial.py 以临时证书在 02 的 127.0.0.1:18443 验证 10 条请求，HTML、JS、CSS、发现端点、网盘状态正文与 01 一致，匿名拒绝、登录跳转与无效通配请求状态一致，额外来源被拒绝。已清理临时网关，未复制生产密钥。02 当前可直达五个上游。跨节点来源策略、真实证书续期、实际工作区终端与独立校外客户端仍需在正式切入口前验证。

02 已安装经 APT 索引 SHA-256 核验的 Tailscale 1.106.4，Headscale /health TLS 成功。客户端 inactive、disabled，未复制 01 节点身份。下一步需在 Headscale 独立登记 02，不发布重复子网路由。01 持续通告 192.168.1.0/24。未调整 VPS、任何 DNS 记录或学生入口。临时 SSH 控制连接已关闭。
