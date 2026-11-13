# NFS 个人卷与硬配额

存储管理员工具位于 `scripts/storage/`，负责准备 ext4 项目配额、NFS 目录和静态 PV/PVC 清单。给 Coder 用户开通个人卷时，先在后端创建独立、受硬配额约束的目录，使用实际工作区 Namespace 绑定 Retain PV/PVC，再把同一个 Coder 账号 ID、PVC 与 POSIX ID 发布到模板的 `personal_homes`。

静态卷节点插件、主机准备及回滚见 [NFS 静态卷试点接入](../../docs/NFS-PILOT-ACTIVATION.md)。Coder 的账号和个人卷绑定见 [工作区手册](../coder-pilot/README.md#个人目录和临时盘)。

## 主机只读预检

在 Linux 管理节点执行以下只读检查即可开始盘点磁盘。输入为实际挂载点，先确认文件系统设备、可用容量、挂载选项和 NFS 服务状态。

```sh
python3 portal-storage.py host-preflight --mountpoint "$LAB_DATA_MOUNT"
```

读取 ext4 superblock 需要相应的设备权限。管理员可用 `tune2fs -l` 查看实际挂载设备的 `Filesystem features` 和 `Project quota inode`。安装受保护的 quota helper 后，给预检传入 `--helper`，同时读取内核 accounting/enforcement。报告的 `hostQuotaReady` 只涵盖本机硬配额条件。准备具体用户目录时，继续使用完整配置的 `preflight`，比对文件系统 UUID 和目录挂载。[e2fsprogs 文件系统特性说明](https://raw.githubusercontent.com/tytso/e2fsprogs/v1.47.0/misc/tune2fs.8.in)

变更磁盘特性前先清点同一文件系统上的资产、备份和其他消费者，验证备份恢复并安排维护。计算节点确认后，按重新验收的节点地址填写 NFS 客户端范围，执行导出、CSI 挂载和工作区验收。

## 约定和兼容

- 输入是管理员根据已核对的账号和配额登记生成的完整快照，不能接受普通用户提交的 owner、路径、POSIX ID 或 project ID。JSON 严格拒绝未知字段。新用户零配额不可准备，避免把 0 解释成不限额。
- UUID 使用规范带横线形式；路径转换为小写 id32。UID=GID，10000..2147483647，跳过 65534，不能与服务器账户/组冲突。个人目录 `users/<id32>/home`、工具生成独立租户清单时使用 Namespace `u-<id32>` 和 PVC `home-<id32>`。Coder 试点的 PVC 位于模板指定的工作区 Namespace，发布前单独核对。
- `quota_mib` 是后端 MiB（GiB × 1024），`inode_limit` 同时限制空文件耗尽。生产示例 100 GiB，独立验收示例每人 32 MiB。上限不是容量预留，主会话仍须给既有资产、平台备份及公共数据留预算/告警，不能超额许诺整盘容量。
- 每个 home 绑定一个永久 project ID（100000..2147483647）；`.control/registry.json` version 1 记录 UUID/UID/project/容量/用途和文件系统 UUID。不同 root 在同一文件系统的 project ID 也不能碰撞；新 ID 必须当前用量/限额全零，并由主会话独占该分配范围。注册表不删除、不复用、不自动收缩限额；配置漏掉旧用户、重绑身份或更换存储身份会失败。
- 管理配置结构变更须有版本和迁移策略。身份迁移须使用受控流程并核对持久注册表。

## 本机审阅和构建（无服务器变更）

先复制示例至忽略的 `target/`，由主会话填写真实文件系统 UUID、挂载点、专用根、NFS 名称、compute 节点 /32 和账号与配额；不要修改示例并提交真实环境配置。

```sh
python3 scripts/storage/portal-storage.py render \
  --config deploy/storage/environment.example.json --output target/storage-review
python3 -m unittest discover -s scripts/storage/tests -v
# 干净且已提交的源码；使用已有 Zig 0.15.2，不下载工具或镜像
python3 scripts/storage/build-helper.py --zig /path/to/existing/zig
# 或在具备静态 libc 开发文件的 Linux amd64 上省略 --zig
```

输出包含 `volumes.json`、导出片段、NFSv4-only 配置、集成前置条件及 SHA-256 计划；生成器不执行 kubectl/exportfs/systemctl。`volumes.example.json` 与 `exports.example` 是可审阅示例，不是实际用户清单。构建记录绑定源码 commit、C 源码/ELF SHA-256；未执行的运行验收明确标记 not performed。没有新增容器镜像，沿用现有 CSI，不触发镜像下载/导入。

## 管理员前置条件

1. 审阅只读盘点，取得管理员权限后读取 ext4 superblock 特性。核对现用设备的项目配额特性和挂载状态。
2. 已用同版本工具在独立镜像验证项目配额转换。真实磁盘维护按窗口执行，包含独立备份、消费者停写、离线检查、恢复挂载和内核配额读回。[ext4 项目配额维护方案](../../docs/EXT4-QUOTA-MAINTENANCE.md)
3. 准备原生 NFS 服务包和经过审阅的 helper。在使用 apt 前先查现有归档/缓存并记录确切版本和校验和，不把当前候选版本当成永久锁。helper 直接调用 Linux UAPI，不依赖 quota CLI，但运维检查可能需要 quota 包。
4. 将**整个已审阅工具包**及编译好的 helper 放到 root 所有、父路径不可被普通用户写入的版本目录（例如 `/opt/lab-storage/releases/<revision>/`）。脚本 0644、可执行 helper 0755，配置/计划和 registry 由管理员控制。不能只保护 helper 而让 Python 模块仍可由用户替换。
5. 为 NFS 入口只放行受控 compute 节点，NFSv4.1/4.2 TCP 2049；验证配置禁用 v3/UDP 等非必需入口，启动后核对 `/proc/fs/nfsd/versions` 实际仅启用目标版本。生成器只使用当前 nfs.conf 文档支持的键，不假设未识别的 vers2 参数有效。普通 Pod 必须拒绝直接访问 NFS RPC/2049，不允许用户借用户态 NFS 伪造 AUTH_SYS UID；挂载由节点完成。root_squash 和 Unix 权限不提供敌对主机/已失陷节点隔离，需要受控网络、受限 Pod、主机信任；若要强敌对租户隔离，另行设计 Kerberos/存储隔离。
6. NFS CSI 的 `fsGroupPolicy=File` 会递归改组/权限，与 root_squash 及固定 0700 home 冲突。现有试点使用 `fsGroupPolicy=None`，扩展节点时核对该设置与挂载权限。PV 不设置 uid/gid，mountPermissions 固定 0。Pod 的 fsGroup 仍可用于 Secret/emptyDir，但不得递归修改 NFS；UID/GID 由服务端控制。

## 管理员目录准备和发布

```sh
# 下列命令由集成会话在维护/授权步骤执行；--config 是真实环境的私有副本
python3 portal-storage.py preflight --config "$LAB_STORAGE_CONFIG" --helper "$LAB_STORAGE_HELPER"
python3 portal-storage.py prepare --config "$LAB_STORAGE_CONFIG" --helper "$LAB_STORAGE_HELPER"
# 上一条没有 --execute，只返回只读预检。确认报告通过后才实际准备：
python3 portal-storage.py prepare --config "$LAB_STORAGE_CONFIG" --helper "$LAB_STORAGE_HELPER" --execute
```

预检核对精确挂载点、ext4/UUID、project/quota 特性、prjquota，以及内核 Q_XGETQSTATV 的 **accounting/enforcement 两个标志**；仅“挂载参数存在”或“quota accounting 开启”不足以通过。`directoryPreparationReady` 只指本地目录准备，NFS 服务/防火墙/CSI/实际越限验收是独立发布条件。

准备以 root FD 逐级打开，拒绝符号链接、可写管理员父目录、非普通/多链接 registry、未知数据、已有 project 占用和已有 home 所有权漂移。先锁定并 fsync 注册表、保留身份，再给空 home 设置 project/+P、硬容量及 inode 限额并读回，最后 chown 用户、0700 发布。中断在限额设定前不会让用户获得不限额 home；可按同配置重试。不递归 chown/chmod、不接管既有未知 home、不遍历或删除用户内容。若中断遗留未知临时控制文件，保留现场由管理员核查，不通过清空目录强行重试。

导出仅包含单个 home 和两个 public 子树，不导出 storage 根或 users 总目录。home 为 rw/root_squash，公共目录为服务端 ro/all_squash；公共内容由管理员在服务器本地发布，不能经用户 NFS 写入。subtree_check 加强子目录导出范围检查，但重命名可导致 stale handle，必须实际验证工作区重连，不能宣传为敌对租户隔离。

主会话保存当前配置后，单独安装审阅过的 exports 片段与 NFS 配置、校验有效导出并启动服务；目录工具不代做这些动作。对生成 PV/PVC 先做 server dry-run，验证命名/Namespace 的所有权绑定后统一 apply；Namespace 创建、RBAC/网络/Restricted Pod 准入不在本包。PV 静态预绑定 claimRef，PVC 明确 volumeName 和空 StorageClass，Retain 且没有计算资源 ownerReference。公共 PV 同时 readOnly、ROX、ro 挂载，Pod volumeMount 也必须 readOnly。

## NFS 验收

使用 `acceptance.example.json` 的两个**新合成 UUID/保留 UID**，在独立 storage root/project 范围准备 fixture；不得把真实用户配置改成 purpose=acceptance。该用途创建公共目录下的空 `acceptance-probe`（0777），让写拒绝来自服务端 ro，而不是普通目录权限。

在隔离的 Linux 客户端，以 root 把两个 home 导出分别挂成独立 mountpoint，把 public 导出以 **rw 请求**挂载（服务器仍是 ro）。不要挂 users 总目录。不修改现有生产挂载；节点权限由集成会话协调，工具自己不 mount/unmount，也不建 Pod。

```sh
python3 accept-nfs.py write --config "$LAB_STORAGE_FIXTURE_CONFIG" \
  --home-a /mnt/check/home-a --home-b /mnt/check/home-b \
  --datasets /mnt/check/datasets --models /mnt/check/models \
  --receipt /var/tmp/storage-acceptance.json
# 由集成会话重建这两个客户端 mount，保持同一个后端/PVC，随后：
python3 accept-nfs.py verify --config "$LAB_STORAGE_FIXTURE_CONFIG" \
  --home-a /mnt/check/home-a --home-b /mnt/check/home-b \
  --datasets /mnt/check/datasets --models /mnt/check/models \
  --receipt /var/tmp/storage-acceptance.json
# 审阅保存证据后，同参数以 cleanup 模式仅移除 receipt 所属 checkpoint/空测试目录
```

工具按 UID 分进程、清空 supplementary groups，检查实际 NFS 来源/owner/mode；只创建随机 O_EXCL 测试目录/文件，分块写入并 fsync，默认每人最多 128 MiB，只有 EDQUOT 算硬配额通过，ENOSPC/EIO 不算。另测跨用户读/写 EACCES、公共服务端 EROFS；如果 public 客户端本身 ro 则拒绝，避免把客户端 ro 误当服务端保护。

write 后保留两个 checkpoint，清理仅限其独占创建的填充文件；verify 要求 mount ID 改变、来源相同并核对 hash。它证明 NFS 客户端挂载重建后的数据保留，**不能单独证明 Kubernetes 工作区停止/重开**；主会话还需用最终 CPU 镜像和同一 PVC/UID 做真实 Pod 替换、SSH/VS Code 及网络拒绝测试，记录旧/新 Pod UID、稳定 PVC UID 和 marker。收集静态/动态状态都不应包含凭据或真实数据内容。

## 回滚和保留

先停止新计算/挂载者，按保存的旧版本恢复仅本组件的 exports/NFS 配置并验证有效导出；不要覆盖整份共享 /etc/exports 或直接关掉他人 NFS 服务。未通过验收的 PV/PVC 不开放给业务；已使用的保持 Retain，由主会话审阅重新绑定，禁止自动删除。

普通回滚不取消 quota、不移除 project/+P、不清零限额、不删除 registry/home/PVC，也不自动关闭文件系统特性。账号禁用/SSH 撤销/工作区停止属于访问控制，不能通过删除个人目录实现。备份必须包含永久绑定注册表、身份/限额、数据与 project 元数据；普通 tar/rsync -a 不等于已经保留 project ID。恢复到新文件系统须制定单独的离线 project/所有权恢复和越限演练，本工具拒绝递归“认领”未知数据。

依据：[Linux quota UAPI](https://github.com/torvalds/linux/blob/v6.8/include/uapi/linux/quota.h)、[quota state/enforcement](https://github.com/torvalds/linux/blob/v6.8/fs/quota/quota.c)、[ext4](https://docs.kernel.org/admin-guide/ext4.html)、[exports](https://man7.org/linux/man-pages/man5/exports.5.html)、[CSI NFS v4.13.5 parameters](https://github.com/kubernetes-csi/csi-driver-nfs/blob/v4.13.5/docs/driver-parameters.md)。


## Candidate executor deployment (round 2, joint acceptance)

The executor runs as root on the storage node because the quota helper and the
`0700` homes require it. The Lab API never mounts its socket.

| File | Purpose |
| --- | --- |
| `executor.example.json` | Validated config example (storage, export, runner) |
| `lab-storage-executor.service` | Unix-socket service, hardened systemd unit |
| `lab-storage-runner.service` | Task runner that leases work from the Lab API |
| `executor-rbac.yaml` | Dedicated ServiceAccount with PV/PVC create+get only |

Install order, exact commands and rollback are in `docs/reports/W1-R2.md`
(section "Privileged steps"). Nothing here is installed by the worker.
