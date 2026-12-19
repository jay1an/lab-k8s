# W1 R50-05：初始化镜像与部署清单

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `3cb892d0`；源码/测试提交 **`b8adf0c1`**；本报告另行提交
- 仅改 `deploy/platform/exchange_longhorn/` 与本报告；无 sudo/真实集群/NAS/账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
python3 -IB -m unittest discover -s deploy/platform/exchange_longhorn/tests -v
git diff --check 3cb892d0

cd deploy/platform/exchange_longhorn/schedule
systemd-analyze verify lab-exchange-backup.service lab-exchange-backup.timer
```

```text
Ran 6 tests ... OK
git diff --check 3cb892d0: clean
systemd-analyze verify: exit 0, stdout empty, stderr 0 bytes
```

`lab-exchange-backup.service` 已与中央 `c32f1400` 版本逐字节对齐，保留统筹对 Service 段的
`ProtectSystem=strict`、专用目标 `ReadWritePaths` 和源卷 `ReadOnlyPaths` 修正；timer 同验。

## 2. 改动

- `bootstrap.pod_plan` 按共同接口：
  - 显式 `nodeSelector: {lab.example/role: compute}`，不使用 `nodeName`；
  - 添加 `lab.example/owner-id` 标签、关闭 service links，保留非 root/UID/GID/no token/无提权；
  - 单容器仅在 `/bootstrap` 挂载唯一 PVC；
  - 资源补充临时盘 requests/limits 64Mi/128Mi，CPU/内存维持 50m/64Mi 与 250m/256Mi；
  - 固定八个字符串 args：UID、GID、storage_id、claim、coder_uuid、pvc_uid、
    volume_handle、generation；不生成任何 `command` 覆盖。
- 新增 `bootstrap_entry.py` 作为镜像入口，调用测试使用的同一 `bootstrap.initialize`
  实现；镜像代码与测试逻辑一致。保留 `BOOTSTRAP_SCRIPT` 作为统筹试验等效调用参考。
- 镜像必须为 `@sha256:<64 lowercase hex>` 不可变摘要；缺失、tag、格式错误拒绝。新增
  `image/Dockerfile`、`image/build_offline.sh` 和说明，使用调用方已有的受控基础镜像摘要
  离线构建，`--pull=false`，不联网拉取。测试镜像 `lab.local/lab-exchange-bootstrap@sha256:`
  后接 64 个 a 仅用于合成，不得部署。
- 新增 `tests/bootstrap-pod.example.json` 合成 Pod 清单，供 W3 复核；生成命令写入
  README（`cli.py bootstrap-plan --image ...`）。
- 回归覆盖：缺失/标签镜像、命令覆盖拒绝、非计算节点 nodeSelector 拒绝、真实/伪绑定不一致、
  错误权限/属主/符号链接、初始化入口与实现一致性、既有预检不产 ready、连续备份与隔离恢复。
- 保留默认关闭策略；未修改正式卷、未预授权、未改动旧 home/公共库/Documents/论文。

## 3. 未测范围

1. 全部为本地临时目录和合成 fixture；没有实际构建镜像、运行受控基础镜像、启动 Pod 或验证
   真实 UID 31011/31012、nodeSelector 调度、Longhorn PV/CSI、`/bootstrap` 挂载。
2. `systemd-analyze verify` 仅验证 unit 语法/依赖；未在真实宿主机启动服务、未验证实际
   ProtectSystem 挂载、备份目标写入、密钥/状态受限文件或定时触发。
3. 没有连接真实 W2/W3/W4、集群准入、Nextcloud/DAV；合成镜像摘要及 Pod 清单不是可部署
   产物，正式镜像/发布者/准入仍由统筹配置。
4. 未验证真实初始化对卷根 `lost+found`、子路径挂载、撤权、清理和卷生命周期的影响；未运行
   现场备份或恢复。
5. 未执行 sudo、现场操作、发布或推送。

## 4. 回退

保持 `enabled=false` 和 `LAB_EXCHANGE_BACKUP_ENABLED=false`，不部署合成镜像或 Pod 清单；
若已按批准窗口创建，先停写并卸载工作区/DAV 入口，保留交换卷、备份和用户数据，仅清理本轮
新增 exchange 对象；不删除旧 home、`/nas`、公共库、论文、Documents 或旧 R49 资源，不改
现有 UID/映射。镜像/服务/调度均由统筹另行审批后处理。
