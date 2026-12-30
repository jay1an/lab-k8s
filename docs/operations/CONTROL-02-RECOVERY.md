# lab-control-02 恢复手册

适用于 01、NAS 和集群控制面仍在的情况。02 承载入口、平台应用和两套数据库。先判断损坏范围。只要原数据仍能用，就保留它。已经提交的工作区和训练可能仍在计算节点运行，暂停新建和重复提交，记录运行情况。

## 日常演练

在 01 的 `/home/jay1an/coder/development` 使用发布账号。在没有服务发布、备份轮换和大量文件传输的时段进行。先后运行，逐项看结果。

```bash
python3 -IBu scripts/operations/labctl.py access
python3 -IBu scripts/operations/labctl.py doctor
python3 -IBu scripts/operations/recover_02.py verify-readiness
python3 -IBu scripts/operations/recover_02.py rehearse
python3 -IBu scripts/operations/labctl.py dav
```

[演练入口](../../scripts/operations/recover_02.py)每次新建空的隔离环境，不切流，不接受指定生产目标、凭据参数或生产恢复开关。完整版使用两类输入。

- [平台三库](../../scripts/operations/recovery02/postgres.py)读取 NAS 最近一次加密备份，要求与本机指针一致且不超过 8 小时。包含角色以及 Coder、Keycloak、Policy 三个逻辑库。
- [网盘](../../scripts/operations/recovery02/snapshot.py)默认检查最近 30 小时内的日备文件序列，另用在运行的网盘制作一次独立的加密导出。复用日备的数据库导出、文件分块与校验流程。临时密钥只保存在进程中，回读成功即移除临时密文，不轮换正式日备。输出的 `inventory only` 只证明分片齐备。

**要从真实网盘日备演练**，由恢复口令保管人在 01 的可信终端运行下列命令。此模式不从运行中的网盘取数据。只尝试最近一次日备，缺片、口令不匹配或解密失败都会停止。无需在命令行、聊天、日志和脚本中填入口令。

```bash
python3 -IBu scripts/operations/recover_02.py rehearse --daily
```

该模式要求 NAS 的 `platform-backup` 下只有一份可识别的密钥包。核对包名、解密内容与本机平台备份密钥，按原日备方法派生该批次的网盘密钥。看到 `PASS decrypted scheduled Cloud backup` 后才可记录网盘日备解密成功。仅平台应用可用 `sites`，仅检查数据库端点切换可用 `probe`。两者均不验网盘。

### 成功条件

1. 01 上核对备份时间、输入、离线程序和门户清单。02 必须为 Ready、保留调度并有足够余量。完整演练要求 02 采样可用内存大于 7400 MiB，01 的 `/dev/shm` 空闲大于 6 GiB 且没有启用交换分区。网盘压缩包应在演练容量内，应用 512 MiB、文件 900 MiB、数据库小于 128 MiB。超限时重新评估空间，不能截断备份。
2. 隔离命名空间拒绝进出流量。恢复 Pod 只用有上限的内存卷与节点缓存镜像，禁止访问生产卷和服务账号令牌。使用临时证书、回环地址和本次生成的服务凭据。禁止 Coder 创建工作区，资源服务只检查健康入口，不向真实集群提交任务。
3. 核对三库角色和 10 张核心表。网盘另验 PostgreSQL 16 的五类计数、应用树与文件树内容、Redis 和命令行。用合成论文验重复接收、回执与压缩包。门户经 Caddy 和 Nginx 校验入口、清单、身份配置及全部当前文件。
4. 专用验收学生通过恢复后的 Keycloak 登录 Coder 和网盘，核对 Policy 身份、匿名拒绝、论文入口及个人目录。只在恢复副本上新增随机文件，禁止覆盖，下载逐字节比较。末尾必须同时出现临时命名空间和本地内存文件清理完成的记录。复查生产入口、就绪状态和 DAV。
5. 中断后先看 `kubectl get namespaces -l lab.example/isolated-recovery`。按本次输出的名称、标签、UID 和存活时间核实归属。Pod 最长存活 1500 秒，异常断电可能留下命名空间或 01 的临时目录。仅清理经确认的本次对象，禁止通配删除 NAS 内容。未确认清理前将本次记为未完成。

## 发生故障时

| 现象 | 先查什么 | 处理边界 |
| --- | --- | --- |
| 只有外部连接失败 | 从 LAN 查域名、证书、`.206:443` 和三站状态，再核对运维子网路由 | 内网正常时保留数据库、工作区和文件卷。远程路线与网站服务分开处理 |
| 网站不可用，02 仍 Ready | 原机的 `lab-edge.service`、集群内服务端点、[平台数据库就绪](RUNBOOK.md#平台数据库维护)、挂载和容量 | 先修入口或对应服务。只读恢复时等待数据库就绪，勿删除探针或初始化空库 |
| 02 不可达或需换机 | 确认旧机电源、存储访问与网络隔离状态，记录现有工作负载、卷绑定和最后写入时间 | 断联不能证明旧机已停止。确认旧机无法继续写入后才允许另一实例接管。保留旧盘、原卷、日志和备份点 |
| 01 或 NAS 也损坏 | 先恢复控制面、节点信任、DNS 和 NAS 的可读性 | 参见[平台备份与密钥](../../scripts/operations/platform-backup/README.md)。etcd 快照不含宿主密钥、数据库文件和学生卷 |

### 在 02 离线时查所需镜像

在 01 的项目目录运行下列命令，不访问集群、备份或凭据。

```bash
python3 -IB scripts/operations/recover_02.py images
```

[清单](../../scripts/operations/recovery02/runtime.py)与恢复容器使用相同的程序版本。当前有 6 个平台镜像和 4 个网盘镜像。平台镜像核对完整摘要。网盘的本地别名只含部分摘要，另核对 linux/amd64 清单摘要和容器运行时报告的配置摘要。导入仓库名可能不同。清单不含镜像文件，仍需从可用的离线源取得镜像。宿主机上的 Caddy、证书和 Tailscale 单独恢复。

### 换机时的恢复顺序

1. **冻结写入。** 关闭对外写入口，暂停依赖数据库或网盘的分发、归档、后台同步和备份轮换，记录原启停状态。防止集群在数据就绪前把写服务调度到空目录。保留工作区、Longhorn 和 NAS 原件。不要重新启动 01 上的旧 Compose 或旧平台数据库。
2. **重建主机。** 按现有资产记录恢复 02 身份、`192.168.1.206`、系统盘与 `/data` 数据盘、时钟、可信证书、containerd 及 kubelet。先核实旧节点身份已撤销，保留 `SchedulingDisabled` 和 `lab.example/reserved=pending:NoSchedule`。核对节点、网络、服务地址及原卷的节点亲和性，避免相同主机名绑定到空目录。
3. **准备不可变程序。** 将[恢复清单](#在-02-离线时查所需镜像)与实际工作负载定义逐个核对，按摘要从受信任的离线来源导入。早期迁移脚本的 Policy 基础镜像已过期，且包含历史主机校验和切换逻辑，不能在新机上原样重跑。确认下表中的本地程序、数据库、NAS 子目录和权限。
4. **恢复独立副本。** 能复用原盘时先在副本上做完整性检查。回退数据时按业务影响选取备份点，先在空目录还原，禁止向现存生产目录解包。先恢复 PostgreSQL 18 角色和三库，再恢复网盘同一批次的 PG16、应用和文件。平台各库与网盘分别导出，不能假定同一秒一致。核对时间差内的账号、任务、论文回执和文件变更。遇到冲突先保留两份并核实，不能用旧索引覆盖 NAS 较新的文件。
5. **先内测再切换。** 确认只有一个可写实例，启动平台数据库和登录，再启动 Coder、Policy、Resources、门户与网盘。Redis 使用新的缓存。平台库做逻辑恢复会生成新的数据库系统标识。先独立核对恢复批次、数据库归属、卷和业务数据，再审查更新[维护工具](../../scripts/operations/recovery02/rollout.py)中的 `SYSTEM_IDENTIFIER`，禁止自动信任陌生实例。按现网集群密钥重新核对连接和 OIDC，不把演练临时密码或测试证书带入生产。检查 Caddy 实际转发、网盘内部 IdP、SNI、允许的来源和工作区域名。先用定向地址验证，最后开放入口。01 保留证书签发与 `lab-edge-send.timer`，02 检查 `lab-edge-rotate.timer`。换机后核对投递身份、运维 VPN 节点与路由批准，严禁两机并用同一节点身份。参见[网关交接记录](../reports/CONTROL-02-EDGE.md)。
6. **复查并解冻。** 按本页检查入口和数据库，在可信终端完成一次正式统一登录。检查已运行的工作区、历史训练、网盘只读公共库与个人目录。核对队列后再逐批恢复后台任务和备份，确认首轮成功。若未开放写入且验收失败，隔离新机并回到上一份已验证状态。开放写入后出现问题先停写并保留新差量，再决定如何合并，禁止直接恢复旧库。

### 必须核对的材料

| 材料 | 位置及核对要点 |
| --- | --- |
| 数据库 | 02 的 `/var/lib/lab-platform-02/postgres` 对应 `candidate-pg-data-02`。本机 `/data/lab-platform-02/postgres-backups` 对应 `candidate-pg-backups-02`。外部恢复点在 NAS 的 `platform-backup/lab-pg-v1` |
| Coder 运行工具 | 02 的 `/var/lib/lab-platform-02/runtime-pack`。源包在 01 的 `/data/lab-candidate-r8/runtime-pack`。核对 Terraform、providers、原助手和单独保存的 R50 助手，见[实际校验](../../scripts/operations/recovery02/tools.py) |
| 离线程序 | 01 的 `/data/lab-assets/offline-builds` 下 `recovery-02` 保存 Caddy 与 R50 助手，`service-programs` 和 `service-releases` 保存服务程序与回退包，`portal-releases` 保存压缩切换前的原件。当前网页用固定提交的构建结果和[版本清单](../../scripts/operations/r71/versions.py)核对 |
| 网盘本地状态 | 02 的 `/var/lib/lab-platform-02/cloud-state/app` 和 `cloud-state/db` 分别为 UID 99 和 70。正式网盘日备位于 NAS 的 `platform-backup/lab-cloud-live-v1`，含数据库、应用和五个数据子目录 |
| 网盘 NAS 挂载 | 核对 02 的 `/var/lib/lab-platform-02/cloud-nas` 各子挂载的来源及实际读写标记。生产 `live-data` 对应 NAS 上的 `research-archive/nextcloud-data`，可写。公共数据集、模型、历史存档、论文回执与新版归档在应用侧只读。禁止把整个 NAS 根挂进容器 |
| 独立存储 | 个人盘与实验盘由计算节点 Longhorn 提供。确认原挂载和账号对应关系，不能用网盘日备替代这些卷的恢复 |

**演练范围。** 这条命令在已经装好系统并缓存镜像的 02 上从空应用目录演练。断电、换盘、重新安装系统、异机导入镜像、真实证书投递、VPN 重新入网、生产切流、Longhorn 整卷恢复和自动接管仍需独立验证。演练时间不代表故障恢复承诺。
