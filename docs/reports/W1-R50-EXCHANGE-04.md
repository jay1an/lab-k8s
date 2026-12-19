# W1 R50-04：初始化身份、预检边界与连续备份

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `1f3aec92`；源码/测试提交 **`6f490708`**；本报告另行提交
- 仅改 `deploy/platform/exchange_longhorn/` 与本报告；无 sudo/真实集群/NAS/账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
(cd deploy/platform/exchange_longhorn && python3 -IB -m unittest discover -s tests -v)
git diff --check 1f3aec92
```

```text
Ran 6 tests ... OK
git diff --check 1f3aec92: clean
```

测试覆盖本轮回归：

- 行/候选完整绑定、namespace、pending、claim、UID/GID、代次一致才生成初始化 Pod；
  递归把所有 `posix_uid` 改成 32000 的 fixture 深拷贝被拒绝；pending-only 正常行仍可用；
  disabled candidate 被拒绝。
- 无 `bootstrap` 观察可生成初始化计划，但 `plan.expected` 不含 `publishable=true`、`ready`
  或 `policy_observation`；正式 `verify` 缺少/不匹配 bootstrap 观察时拒绝。
- `lost+found` 模式按 `stat` 实际模式报告（测试改为 0755 后输出 0755，不再写死 0700）。
- 停写/快照证据缺少 storage_id/coder_uuid/nc_uid/posix_uid/generation、collector 不可信、
  错人、旧代次均拒绝；受限密钥缺失/权限/符号链接拒绝。
- 同一服务入口、同一临时备份根和密钥连续两次备份不同内容，自动生成不同快照 ID，分别
  隔离恢复到新目标并核对内容；显式重名快照仍拒绝覆盖；服务默认禁用路径退出非零。
- 既有 AES-256-GCM 两日/同名文件/错密钥/损坏块/乱序/保留 14 份/30h 检查及 R50-02/03
  测试保持通过。

## 2. 修改

- `bootstrap.pod_plan` 严格要求 row 与 candidate 的完整六字段绑定、namespace、pending、
  claim/PVC 身份和 generation 一致，使用候选绑定生成非 root Pod；拒绝不一致、禁用和撤权，
  不混用另一份 UID。
- 移除预检对外复用 ready 输出：`plan.expected` 仅为 preflight 内部结果，不含可发布字段；
  只有正式 verify 校验真实 `bootstrap` 观察（包含真实 lost+found stat 模式）后才返回
  ready/policy_observation。
- `execution.backup_once` 要求完整绑定/代次匹配、可信 `collector`（coordinator/lab-control/
  lab-ops/admin-console）和 `verified` 停写或快照状态；缺项、错人、旧代次、不可信采集方
  拒绝。服务入口使用相同路径，不再使用固定 `daily`；无名称时生成唯一 ID，已有显式快照
  仍拒绝覆盖。
- systemd 示例保留 `ProtectSystem=strict`，仅将专用 `/var/lib/lab-exchange-backup` 加入
  `ReadWritePaths`，源卷只读；仍默认 `LAB_EXCHANGE_BACKUP_ENABLED=false`。
- 更新 README、CLI 参数与服务示例，新增 `tests/state-evidence.example.json`。

## 3. 未测范围

1. 所有测试仍是本地临时目录、合成 binding/observation/state evidence；未运行真实 Longhorn
   集群、UID 31011/31012 容器、PVC/PV/CSI、双节点或 share-manager 现场流程。
2. 未在真实 systemd 主机启动服务，未验证 ProtectSystem 真实挂载/写路径、密钥挂载、独立
   备份目标、异地副本或 14 份/30h 调度告警；服务示例未安装。
3. 未连接真实 W2/W3/W4 服务、Nextcloud、DAV 或生产网络；没有执行真实初始化、备份或恢复
   到现场 NAS/用户数据。
4. 未验证真实 lost+found 属主/模式与 Pod 运行身份组合、卷根 subPath 挂载或整卷灾难恢复。
5. 默认关闭，未创建任何现场对象、Key、StorageClass、PVC、Pod 或 timer。

## 4. 对接与回退

- W1 仍需统筹执行 pending→PVC 观察→bootstrap（协调者隔离）→真实 bootstrap 观察→正式
  verify→W2 ready→W3/W4 联调；连续备份需管理侧提供受限密钥、停写/快照 evidence、专用
  目标、RBAC、告警、独立副本和恢复 runbook。
- 回退：保持候选 `enabled=false` 和 `LAB_EXCHANGE_BACKUP_ENABLED=false`；若已按批准窗口
  创建，先停写并卸载工作区/DAV 入口，保留交换卷、备份和用户数据，仅删除本轮新增 exchange
  对象；不删除旧 home、`/nas`、公共库、论文、Documents 或旧 R49 资源，不改 UID/映射。
