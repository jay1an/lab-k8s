# W1 R50-03：Longhorn files 初始化与离线备份入口

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `799dccb0`；源码/测试提交 **`3a34cd01`**；本报告另行提交
- 仅改 `deploy/platform/exchange_longhorn/` 与本报告；无 sudo/真实集群/NAS/账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH GOPROXY=off GOTOOLCHAIN=local
(cd deploy/platform/exchange_longhorn && python3 -IB -m unittest discover -s tests -v)
git diff --check 799dccb0 HEAD
```

```text
Ran 5 tests ... OK
git diff --check 799dccb0 HEAD: clean
```

测试实际覆盖：

- 初始化：本地临时卷根由可信 UID/GID 创建 `files` 0700；重复执行幂等且不递归改子文件权限；
  错误属主/错误权限/额外顶层项拒绝；Pod 使用非 root UID/GID、只挂卷根 `/bootstrap`、
  no service-account token、drop ALL、禁止提权；disabled candidate 和缺失/不匹配 bootstrap
  观察不能得到 ready 或 policy_observation。
- 备份入口：默认关闭；验证了停写/快照 state evidence、仅备份 `files` 子目录；受限 0600
  密钥文件可用，0644/缺失/符号链接拒绝；失败保留旧备份；隔离恢复验证所有文件摘要，目标在
  原卷内被拒绝，禁止写回原卷；既有 AES-256-GCM 两日/错密钥/损坏块/乱序/保留 14 份/30h
  检查等测试保持通过。
- 保留 R50-02 的 pending-only candidate、PVC labels/annotations、九字段 policy_observation
  和严格观察字段；verify 仍保持原 W2 ready 输出字段不变。

## 2. 实现与接口

- 共享卷布局固定为 `files/`，属主/GID 为绑定 `posix_uid`、0700；卷根只允许 `lost+found`
  与 `files`。`bootstrap.py`：
  - 校验 pending candidate、专属 PVC 身份/容量/副本和真实 observation 后才生成清单；
  - 生成非 root 一次性 Pod：runAsUser/Group 为可信 UID、`/bootstrap` 挂卷根、无特权、
    无 token、只读根文件系统；Pod 内命令安全创建/校验 `files`，拒绝链接、错误属主/权限和
    非预期顶层项，不递归改权；失败不产生成功的可信观察；
  - `tests/observation.example.json` 和新测试展示可信 bootstrap 观察字段，`verify` 默认
    要求匹配的 `bootstrap` 证据（storage_id/coder_uuid/pvc_uid/volume_handle/generation、
    files uid/gid/mode、lost+found、no_symlinks），缺失或不匹配不得推荐 ready；
  - Pod 命令与 `cli.py bootstrap-plan` / `bootstrap-init` 可离线检查；实际初始化仍必须由
    统筹在隔离环境执行，不能给学生开放卷根挂载权限。
- `execution.py` / CLI backup：
  - 备份入口默认关闭，需显式 `--enable` 和已核实 state evidence；
  - 只从 `<volume>/files` 读取，state 仅接受 `stopped`/`snapshot`；
  - 独立密钥从受限常规文件读入 32 字节，缺失、权限宽松或符号链接拒绝；
  - `restore_isolated` 只恢复新空目标，校验全部内容摘要并拒绝目标落在原卷内，不写回原卷；
  - `schedule/lab-exchange-backup.service` 改为调用 `schedule/backup_entry.py`，默认
    `LAB_EXCHANGE_BACKUP_ENABLED=false`；未安装/未启用。
- 实际管理侧接线仍需要：PVC/PV 绑定与停写/快照证明、受限密钥挂载、独立备份目标与异地
  副本、调度 RBAC/CronJob、失败及 30h 告警、初始化和恢复的统筹授权流程。

## 3. 未测与边界

1. 所有测试使用本地临时目录、合成账号/fixture/observation；没有运行真实 Longhorn Pod、
   `bootstrap` 容器 UID 31011/31012、真实 PVC/PV/CSI、双节点调度、share-manager 或挂载子路径。
2. 没有验证实际集群中卷根 `lost+found` 的属主/模式与 Pod 运行身份的组合，也没有现场执行
   初始化后 W3/W4 同时挂 `subPath=files`；这些需统筹在隔离集群复测。
3. 没有运行真实备份调度、独立 NAS/异地目标、真实密钥管理、14 份保留/30h 告警或整卷灾难
   恢复；本地调度包装只验证默认关闭和离线路径。
4. 没有连接真实 W2 授权、W3 配额/工作区或 W4 DAV；没有修改中央验收脚本或其他 worker 树。
5. 未安装或发布任何 StorageClass/PVC/Pod/timer/密钥/网络策略；现有 home、R49 NFS、公共库、
   论文和 Documents 未改。

## 4. 回退与依赖

- 依赖统筹在隔离环境完成 pending→PVC 观察→初始化/preflight→verify→W2 ready→W3/W4 联调；
  W1 当前只输出候选、清单和可离线验证的入口，不自行创建对象。
- 回退：保持 `enabled=false` 和 `LAB_EXCHANGE_BACKUP_ENABLED=false`；若已按批准窗口创建，
  先停写并卸载工作区/DAV 入口，保留交换卷、备份和用户数据；只删除本轮新增 exchange 对象；
  不删除旧 home、`/nas`、公共库、论文、Documents 或旧 R49 资源，不改现有 UID/映射。
