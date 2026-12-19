# W1 R50：独立 Longhorn 交换卷与加密备份

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `e808de4f`；源码/测试提交 **`9cc59bec`**；本报告另行提交
- 仅新增 `deploy/platform/exchange_longhorn/` 与本报告；无 sudo/现场/真实集群/账号/数据

## 1. 复跑命令与结果

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
export PATH=/home/jay1an/coder/tools/go/bin:/home/jay1an/coder/toolchain/bin:$PATH
export GOPROXY=off GOTOOLCHAIN=local
git diff --check
cd deploy/platform/exchange_longhorn
python3 -IB -m unittest discover -s tests -v
```

```text
Ran 3 tests ... OK
git diff --check: clean
```

测试使用 `tests/fixtures.json`（从中央 R50 统一夹具复制的合成账号）和 `tests/observation.example.json`。
覆盖：

- 静态 StorageClass：`lab-exchange-longhorn`、driver.longhorn.io、Retain、扩展、
  `numberOfReplicas: "2"`、`shareManagerNodeSelector: "lab.example/role:compute"`；
  每个绑定 PVC `exchange-<storage_id>` 在 `coder-u-<coder_uuid>`、RWX、10Gi；默认 `enabled=false`，
  pending 的 `pvc_uid`/`volume_handle` 为空。
- 观察验证器：缺观察/dry-run/未观察/错误 namespace/claim/PVC UID/PV claimRef/CSI/
  volumeHandle/重复副本节点/控制节点 share-manager 全部拒绝；只有两个不同计算节点副本健康、
  share manager 就绪、PVC Bound/容量/Retain/类准确且候选启用时返回 `publishable=true` 和建议
  ready 记录；pending 记录或 fixture ready 单独不能通过。
- AES-256-GCM（`cryptography` 库，不是自制算法）分块备份/恢复：嵌套中文路径、用户文件
  `backup-manifest.json`、两日快照分别恢复；备份树无 nc_uid/coder_uuid/用户文件名明文；
  错人、已禁用 binding、历史 generation 未显式授权、覆盖目标、错误密钥、缺块、损坏块、
  乱序块、未完成 `.part` 均拒绝且目标不可见；写入失败保留旧 bundle；14 份保留；31 小时
  status 标记 stale/unverified。

## 2. 接口样例与改动范围

- `contract.py`：六字段绑定 + pending/ready/revoked 夹具校验；Longhorn 类/PVC 生成；
  candidate 默认关闭，只生成 pending；`validate_candidate` 严格校验实际类、PVC、claim、
  namespace、generation。
- `verify.py`：供 W2 的真实观察 JSON 验收入口，输出机器可读
  `{publishable, ready, problems}`；缺/失败证据不放行，不把 dry-run 当调度成功；检查 PVC/PV/
  CSI/绑定/Ready/容量/实际两节点副本与 share manager。
- `vault.py`：独立日备/恢复加密库；AES-256-GCM 分块、加密清单（路径/身份/文件名均不明文）、
  只允许受控只读/停写源、拒绝不完整上传、14 份保留、30 小时检查、失败保留旧备份、恢复新空
  目标且拒绝覆盖/错人/错误密钥/损坏/缺失/乱序块；历史 generation 需显式授权。
- `cli.py`：candidate/verify/backup/restore/status。
- `schedule/lab-exchange-backup.{service,timer}`：**禁用**样例（service 为 `/bin/false` 占位），
  未安装未启用。
- 样例路径：`tests/fixtures.json`、`tests/observation.example.json`、
  `schedule/`；无敏感信息。
- 未复用旧 NFS PV、`/nas` 直挂、`lab-home-longhorn` 类/标签；未改 home 日备、Documents、
  论文、datasets/models、旧 R49 生成器或中央服务。

## 3. 未实测范围

1. 所有测试为本地临时目录、合成夹具/observation；未连接 Kubernetes/Longhorn、真实账号、
   NAS、下一层集群、真实密钥或现场调度。实际双节点调度、PVC/PV/CSI/Ready、副本跨节点、
   share-manager 位置和容量/配额仍需现场采集后由 verifier 判定。
2. 远程备份目标、独立故障域、加密密钥管理与轮换、NAS 99 映射下的实际保密/删除风险、
   14 份保留与 30h 告警调度尚未现场验证；本地加密测试使用临时随机密钥，不能当作现场备份
   成功或独立备份证明。
3. W2 的 pending/observation 生成与 W3 的配额/workspace 注入尚未联调；当前只用统一夹具
   和样例 observation，未写真实 Nextcloud/工作区/集群对象。
4. 时间/过期检查使用本地时钟参数；真实调度持久化和告警未验证。
5. 没有安装或启用任何 Longhorn StorageClass/PVC、备份 timer、密钥或网络策略。

## 4. 联调依赖与回退

- 依赖 W2 授权/绑定输出（storage_id、coder_uuid、nc_uid、posix_uid、enabled、generation）
  和真实 observation；依赖 W3 配额/工作区映射、W4 服务与网络策略；只有 W1 verifier 确认
  PVC/PV/CSI/绑定/Ready/实际副本/容量和真实观察后，才向 W2 输出建议 ready。
- 默认 `enabled=false`，不创建现场 StorageClass/PVC/备份调度。未配对/未授权/停用/冲突时
  不产生 ready，保留旧用户和旧入口。
- 回退：保持候选关闭，不向现场下发候选对象；若后续已按批准窗口创建，先停写并卸载新卷/
   入口，保留卷、备份和用户数据，仅删除本轮新增 exchange 对象；不删除旧 home、`/nas`、
   公共库、论文、Documents 或旧 R49 资源，不改现有 UID/映射。
